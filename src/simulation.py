import csv
from turtle import write
import simpy
import random
import math


# TOTAL_STUDENTS = sum(zoneQuotas.values())
studentsDroppedOff = 0
teacherTalks = 0

# queue initialization
carQueueCount = 0
maxQueueSize = 0

# list of car wait times
carWaitTimes = []

# holds data for each of the vehicles
carRecords = [] 

def runSimulation(config, simulationName):
    # run simulation
    if __debug__:
        print("simulation started")

    # car loop layout
    carloopLayout = config["CAR_LOOP"]["LAYOUT"]
    carLoopStudentCounts = config["CAR_LOOP"]["STUDENT_COUNTS"]

    # number of spots in the loading/unloading zone
    numLoadingUnloadingSpots = len(config["CAR_LOOP"]["LAYOUT"])
   
    # first spot in the loading / unloading zone
    firstLoadingUnloadingSpot = numLoadingUnloadingSpots - 1

    # total number of students
    totalStudents = sum(config["CAR_LOOP"]["STUDENT_COUNTS"])

    # determine zone max students. note that the config file is parsted as strings, so we need to convert to int to match the 
    classroomQuotas = {i: q for i, q in enumerate(carLoopStudentCounts) if q > 0}

    class StrictSingleLaneLoadingUnloadingZone:
        def __init__(self, env, layout):
            self.env = env
            self.spots = [simpy.Resource(self.env, capacity=1) for _ in range(len(layout))]
            self.spotOccupants = [None] * len(layout)

        def isSpotFree(self, spotIndex):
            return self.spotOccupants[spotIndex] is None


    # what happens when a car arrives            
    def carProcessing(env, carID, arrivalBlock, carLoop, neededSpot, numKids, arrivalTime = None):
        # model a car arriving at school and track it through process
        global studentsDroppedOff, carQueueCount, maxQueueSize, teacherTalks

        # car arrived
        if arrivalTime is None:
            arrivalTime = env.now

        if __debug__:
            print(f"{env.now:.2f}: {carID} arrived")

        # if the first spot isn't open, they sit in the queue until it frees up
        if not carLoop.isSpotFree(firstLoadingUnloadingSpot):
            carQueueCount += 1
            if (carQueueCount > maxQueueSize):
                maxQueueSize = carQueueCount
            
            if __debug__:
                print(f"{env.now:.2f}: {carID} joined the queue. Current queue size: {carQueueCount} cars.")
            
            # wait until first spot opens up
            while not carLoop.isSpotFree(firstLoadingUnloadingSpot):
                yield env.timeout(0.05)

            # car no longer in queue
            carQueueCount -= 1

        # car enters the loading/unloading zone
        with carLoop.spots[firstLoadingUnloadingSpot].request() as req:
            yield req
            carLoop.spotOccupants[firstLoadingUnloadingSpot] = carID
            currentSpot = firstLoadingUnloadingSpot
            if __debug__:
                print(f"{env.now:.2f}: {carID} entered the loading/unloading zone. Current spot: {currentSpot}, Needed Spot: {neededSpot}")

            # car moves forward, spot by spot, until it reaches the needed spot, then it loads/unloads, then it continues to move forward until it exits
            while currentSpot >= 0:
                if currentSpot == neededSpot:
                    loadUnloadDuration = random.uniform(config["MIN_TIME_LOAD_UNLOAD_MIN"], config["MAX_TIME_LOAD_UNLOAD_MIN"])
                    # increase the load unload time if there is more than 1 kid
                    loadUnloadDuration *= (1.0 if numKids == 1 else 1.3)

                    # Check if the car will have a teacher talk
                    if random.random() < config["CHANCE_OF_TEACHER_TALK"]:
                        teacherTalks += 1
                        loadUnloadDuration += random.uniform(config["MIN_TEACHER_TALK_TIME_MIN"], config["MAX_TEACHER_TALK_TIME_MIN"])
                        
                        if __debug__:
                            print(f"{env.now:.2f}: {carID} had a teacher talk")
                        
                    yield env.timeout(loadUnloadDuration)

                    if __debug__:
                        print(f"{env.now:.2f}: {carID} completed loading/unloading of {numKids} kids")

                    studentsDroppedOff += numKids

                nextSpot = currentSpot - 1
                if (nextSpot >= 0):
                    # wait for space to clear
                    while not carLoop.isSpotFree(nextSpot):
                        yield env.timeout(0.05)

                    # move forward
                    with carLoop.spots[nextSpot].request() as nextReq:
                        yield nextReq
                        carLoop.spotOccupants[nextSpot] = carID
                        carLoop.spotOccupants[currentSpot] = None

                        # time to move to the next spot
                        driveDuration = random.uniform(config["MIN_ZONE_MOVE_TIME_MIN"], config["MAX_ZONE_MOVE_TIME_MIN"])
                        yield env.timeout(driveDuration)

                        currentSpot = nextSpot

                        if __debug__:
                            print(f"{env.now:.2f}: {carID} moved forward. Current spot: {currentSpot}")
                else:
                    # Made to exit point
                    carLoop.spotOccupants[currentSpot] = None

                    # calculate metrics for this car
                    exitTime = env.now
                    totalTimeSpent = exitTime - arrivalTime
                    carWaitTimes.append(totalTimeSpent)

                    if __debug__:
                        print(f"{env.now:.2f}: {carID} exited. (Total processing time: {totalTimeSpent:.2f} mins)")

                    carRecords.append({
                        "SimulationName": simulationName,
                        "CarID": carID,
                        "ArrivalBlock": arrivalBlock,
                        # Add 1 to align because zero based is weird for some folks
                        "AssignedClassroom": neededSpot + 1,
                        "NumKids": numKids,
                        "ArrivalTime": round(arrivalTime, 2),
                        "ExitTime": round(exitTime, 2),
                        "WaitTime": round(totalTimeSpent, 2)
                    })
                    break

    def generateCarRosters(targetSpotPool):
        # precalculate the entire car config based on remaining class rosters
        mockZoneQuotas = {s: classroomQuotas[s] for s in targetSpotPool if s in classroomQuotas}
        roster = []
        while True:
            active = [spot for spot, quota in mockZoneQuotas.items() if quota > 0]
            if not active:
                break

            #select the spot to drop off at
            neededSpot = random.choice(active)

            # how many kids?
            maxPossibleKids = min(2, mockZoneQuotas[neededSpot])
            numKids = random.choices([1,2], weights=[0.9, 0.1])[0] if maxPossibleKids == 2 else 1
            mockZoneQuotas[neededSpot] -= numKids
            roster.append((neededSpot, numKids))
        return roster
       
    # simulate cars 
    def carGenerator(env, carLoop):
        global carQueueCount, maxQueueSize
        carCount = 0

        # Process each window in the config
        for window in config["WINDOWS"]:
            windowID = window["ID"]
            startTime = window["START_MIN"]
            duration = window["DURATION_MIN"]
            targetSpots = window["TARGET_SPOTS"]

            # Build the car roster for this window
            windowCarRoster = generateCarRosters(targetSpots)
            if not windowCarRoster:
                continue  # Skip this window if there are no cars to generate

            if __debug__:
                print(f"{env.now:.2f}: Starting window {windowID} at {startTime} mins for duration {duration} mins with target spots {targetSpots}. Total cars to generate: {len(windowCarRoster)}")

            # Early arrivers for the window
            numEarlyCars = min(random.randint(config["MIN_NUM_EARLY_ARRIVERS"], config["MAX_NUM_EARLY_ARRIVERS"]), len(windowCarRoster))

            # Determine exact arrival times for early cars
            # For first window, they sit at 0.00, for window 2+, they arrive 3 minutes before their window starts
            # TODO: Make this 3 minutes configurable in the config file
            earlyArrivalTimes = 0.0 if windowID == 1 else max(0.0, startTime - 3.0)  

            if env.now < earlyArrivalTimes:
                yield env.timeout(earlyArrivalTimes - env.now)

            if __debug__:
                 print(f"[Window {windowID} Pre-Arrival] {numEarlyCars} early cars stacking up at minute {env.now:.2f}.")

                    # Queue up the early arrivals sequentially before the window opens
            for _ in range(numEarlyCars):
                carCount += 1
                targetSpot, numKids = windowCarRoster.pop(0)
                env.process(carProcessing(env, f"W{windowID}_Early_{carCount}", "EARLY", carLoop, targetSpot, numKids, arrivalTime=earlyArrivalTimes))
                # Micro-delay ensures chronological order within SimPy's scheduler
                yield env.timeout(0.0001)
            
            # Calculate the rolling interval for the remaining cars in the wave
            if windowCarRoster:
                windowInterval = duration / len(windowCarRoster)
            else:
                windowInterval = 1.0

            # Wait and hold the rolling spawner until the formal window opens
            if env.now < startTime:
                yield env.timeout(startTime - env.now)

            if __debug__:
                print(f"{env.now:.2f}: --- WINDOW {windowID} RUSH HOUR OPEN ---")
        
            # Stream the remaining rolling traffic for this window
            while windowCarRoster:
                carCount += 1
                targetSpot, numKids = windowCarRoster.pop(0)
                env.process(carProcessing(env, f"W{windowID}_Car_{carCount}", "RUSH", carLoop, targetSpot, numKids))
                if windowCarRoster:
                    yield env.timeout(random.expovariate(1.0 / windowInterval))

    
    ############################
    # run the actual simulation
    ############################

    # only set a seed if we are in debug mode
    if __debug__:
        random.seed(config["RANDOM_SEED"])

    env = simpy.Environment()
    
    if __debug__:
        print("car loop layout: " + str(carloopLayout))
        print("total students: " + str(totalStudents))
        print("classroom quotas: " + str(classroomQuotas))

    # create the car loop
    carLoop = StrictSingleLaneLoadingUnloadingZone(env, carloopLayout)

    # kick off the simulation by starting the car generator process
    env.process(carGenerator(env, carLoop))
    env.run()

    # write car records to CSV file
    csvFilename = config["OUTPUT"]["CSV_FILENAME"]
    csvHeaders = ["SimulationName", "CarID", "ArrivalBlock", "AssignedClassroom", "NumKids", "ArrivalTime", "ExitTime", "WaitTime"]
    with open(csvFilename, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=csvHeaders)
        writer.writeheader()
        writer.writerows(carRecords)

    
    print(f"Total Kids Processed:       {studentsDroppedOff}")
    print(f"Total Cars Spawned:         {len(carWaitTimes)}")
    print(f"Total Clear Time:           {env.now:.2f} minutes")
    print(f"Maximum Queue Size:         {maxQueueSize} cars")

    if carWaitTimes:
        avgWaitTime = sum(carWaitTimes) / len(carWaitTimes)
        maxWaitTime = max(carWaitTimes)
        print(f"Average Wait Time:    {avgWaitTime:.2f} minutes")
        print(f"Max Wait Time: {maxWaitTime:.2f} minutes")
    

    
