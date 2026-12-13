import csv
from os import name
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

# Global variable to track the active window ID
activeWindowId = None
openedWindows = set()

def runSimulation(config, scenario, simulationSeed):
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
    def carProcessing(env, carID, arrivalBlock, carLoop, neededSpot, numKids, assignedWindowId, assignedWindowName, initialArrivalTime, isReloop = False, isFirstW1=False):
        # model a car arriving at school and track it through process
        global studentsDroppedOff, carQueueCount, maxQueueSize, teacherTalks

        # car arrived
        if not isReloop and __debug__:
            print(f"{initialArrivalTime:.2f}: {carID} arrived")

        # 1. if the first spot isn't open, they sit in the queue until it frees up
        if not carLoop.isSpotFree(firstLoadingUnloadingSpot):
            carQueueCount += 1
            if (carQueueCount > maxQueueSize):
                maxQueueSize = carQueueCount
            
            if __debug__:
                print(f"{initialArrivalTime:.2f}: {carID} joined the queue. Current queue size: {carQueueCount} cars.")
            
            # wait until first spot opens up
            while not carLoop.isSpotFree(firstLoadingUnloadingSpot):
                yield env.timeout(0.05)

            # car no longer in queue
            carQueueCount -= 1

        # 2. car enters the car loop and occupies the first spot
        currentSpot = firstLoadingUnloadingSpot
        req = carLoop.spots[firstLoadingUnloadingSpot].request()
        yield req
        carLoop.spotOccupants[firstLoadingUnloadingSpot] = carID

        if __debug__:
            if not isReloop:
                print(f"{env.now:.2f}: {carID} entered the car loop at position {firstLoadingUnloadingSpot}, looking for {neededSpot}.")
            else:
                print(f"{env.now:.2f}: {carID} re-entered the car loop at position {firstLoadingUnloadingSpot}, , looking for {neededSpot}.")

        droppedSuccessfully = False

        # 3. car moves forward, spot by spot
        while currentSpot >= 0:
            if currentSpot == neededSpot:
                if isFirstW1 and assignedWindowId not in openedWindows:
                    if __debug__:
                        print(f"{env.now:.2f}: {carID} (First Window 1 car) arrived at {currentSpot} early and is waiting for Window {assignedWindowId} to open.")

                    while assignedWindowId not in openedWindows:
                        yield env.timeout(0.1)
                
                if assignedWindowId in openedWindows and not droppedSuccessfully:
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
                    studentsDroppedOff += numKids
                    droppedSuccessfully = True

                    if __debug__:
                        print(f"{env.now:.2f}: {carID} completed loading/unloading of {numKids} kids")



            nextSpot = currentSpot - 1
            if (nextSpot >= 0):
                nextReq = carLoop.spots[nextSpot].request()
                yield nextReq
                carLoop.spotOccupants[nextSpot] = carID
                carLoop.spotOccupants[currentSpot] = None
                carLoop.spots[currentSpot].release(req)

                # time to move to the next spot
                driveDuration = random.uniform(config["MIN_ZONE_MOVE_TIME_MIN"], config["MAX_ZONE_MOVE_TIME_MIN"])
                yield env.timeout(driveDuration)
                req = nextReq
                currentSpot = nextSpot

                if __debug__:
                    print(f"{env.now:.2f}: {carID} moved forward. Current spot: {nextSpot}")

            else:
                # Made to exit point
                carLoop.spotOccupants[currentSpot] = None
                carLoop.spots[currentSpot].release(req)

                if droppedSuccessfully:
                    # calculate metrics for this car
                    exitTime = env.now
                    totalTimeSpent = exitTime - initialArrivalTime
                    carWaitTimes.append(totalTimeSpent)

                    carRecords.append({
                        "ScenarioName": scenario["NAME"],
                        "CarID": carID,
                        "ArrivalBlock": arrivalBlock,
                        "AssignedWindow": assignedWindowId,
                        # Add 1 to align because zero based is weird for some folks
                        "AssignedClassroom": carloopLayout[neededSpot],
                        "NumKids": numKids,
                        "ArrivalTime": round(initialArrivalTime, 2),
                        "ExitTime": round(exitTime, 2),
                        "WaitTime": round(totalTimeSpent, 2)
                    })

                    if __debug__:
                        print(f"{env.now:.2f}: {carID} exited. (Total processing time: {totalTimeSpent:.2f} mins)")

                else:
                    # Car was early and must circle back around
                    if __debug__:
                        print(f"{env.now:.2f}: {carID} was too early for Window {assignedWindowId}! Circling around the block...")
                    
                    #circleBackDuration = random.uniform(config["MIN_CIRCLE_BACK_TIME_MIN"], config["MAX_CIRCLE_BACK_TIME_MIN"])
                    #yield env.timeout(circleBackDuration)
                
                    # Spawn the exact same car process process again, maintaining its initial arrival timestamp
                    env.process(carProcessing(env, carID, "EARLY", carLoop, neededSpot, numKids, assignedWindowId, assignedWindowName, initialArrivalTime, isReloop=True, isFirstW1=False))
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
        global carQueueCount, maxQueueSize, activeWindowId
        carCount = 0

        # Process each window in the config
        for window in scenario["WINDOW"]:
            windowID = window["ID"]
            windowName = window["NAME"]
            startTime = window["START_MIN"]
            duration = window["DURATION_MIN"]
            targetSpots = window["TARGET_SPOTS"]

            # Build the car roster for this window
            windowCarRoster = generateCarRosters(targetSpots)

            if not windowCarRoster:
                continue  # Skip this window if there are no cars to generate

            if __debug__:
                print(f"\n====== Preparing {windowName} Configuration =====")

            # Determine exact arrival times for early cars
            # For first window, they sit at 0.00, for window 2+, they arrive 3 minutes before their window starts
            # TODO: Make this 3 minutes configurable in the config file
            earlyArrivalTime = 0.0 if windowID == 1 else max(0.0, startTime - 3.0)  

            if env.now < earlyArrivalTime:
                yield env.timeout(earlyArrivalTime - env.now)

            # Early arrivers for the window
            numEarlyCars = min(random.randint(config["MIN_NUM_EARLY_ARRIVERS"], config["MAX_NUM_EARLY_ARRIVERS"]), len(windowCarRoster))

            if __debug__:
                 print(f"Injecting {numEarlyCars} early arrivals directly into the loop infrastructure.")
           
            # Queue up the early arrivals sequentially before the window opens
            for i in range(numEarlyCars):
                carCount += 1
                targetSpot, numKids = windowCarRoster.pop(0)
                # Mark the first car of the first window
                isFirstW1 = (windowID == 1 and i==0)  
                env.process(carProcessing(env, f"W{windowID}_Early_{carCount}", "EARLY", carLoop, targetSpot, numKids, windowID, windowName,earlyArrivalTime, isFirstW1=isFirstW1))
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

            activeWindowId = windowID
            openedWindows.add(windowID)

            if __debug__:
                print(f"{env.now:.2f}: --- {windowName} RUSH HOUR OPEN ---")
        
            # Stream the remaining rolling traffic for this window
            while windowCarRoster:
                carCount += 1
                targetSpot, numKids = windowCarRoster.pop(0)
                env.process(carProcessing(env, f"W{windowID}_Car_{carCount}", "RUSH", carLoop, targetSpot, numKids, windowID, windowName, env.now, isFirstW1=False))
                if windowCarRoster:
                    yield env.timeout(random.expovariate(1.0 / windowInterval))

            remainingWindowTime = max(0.0, (startTime + duration) - env.now)
            yield env.timeout(remainingWindowTime)
            activeWindowId = None

    
    ############################
    # run the actual simulation
    ############################

    # only set a seed if we are in debug mode
    if __debug__:
        random.seed(simulationSeed)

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
    csvHeaders = ["ScenarioName", "CarID", "ArrivalBlock", "AssignedWindow", "AssignedClassroom", "NumKids", "ArrivalTime", "ExitTime", "WaitTime"]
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
    

    
