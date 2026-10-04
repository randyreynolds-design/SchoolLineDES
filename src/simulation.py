import simpy
import random
import math


## TOTAL_STUDENTS = sum(zoneQuotas.values())
studentsDroppedOff = 0
teacherTalks = 0

## queue initialization
carQueueCount = 0
maxQueueSize = 0

## list of car wait times
carWaitTimes = []

def runSimulation(config):
    ## run simulation
    if __debug__:
        print("simulation started")

    ## number of spots in the loading/unloading zone
    numLoadingUnloadingSpots = len(config["loadingUnloadingZones"])

    ## first spot in the loading / unloading zone
    firstLoadingUnloadingSpot = numLoadingUnloadingSpots - 1

    ## total number of students
    totalStudents = sum(item["numStudents"] for item in config["loadingUnloadingZones"])

    ## determine zone max students
    zoneQuotas = {numLoadingUnloadingSpots - index - 1: zone["numStudents"] for index, zone in enumerate(config["loadingUnloadingZones"])}

    class StrictSingleLaneLoadingUnloadingZone:
        def __init__(self, env, numSpots):
            self.env = env
            self.spots = [simpy.Resource(self.env, capacity=1) for _ in range(numSpots)]
            self.spotOccupants = [None] * numSpots

        def isSpotFree(self, spotIndex):
            return self.spotOccupants[spotIndex] is None


    ## what happens when a car arrives            
    def carProcessing(env, name, carLoop, neededSpot, numKids, arrivalTime = None):
        ## model a car arriving at school and track it through process
        global studentsDroppedOff, carQueueCount, maxQueueSize, teacherTalks

        ## car arrived
        if arrivalTime is None:
            arrivalTime = env.now

        if __debug__:
            print(f"{env.now:.2f}: {name} arrived")

        ## if the first spot isn't open, they sit in the queue until it frees up
        if not carLoop.isSpotFree(firstLoadingUnloadingSpot):
            carQueueCount += 1
            if (carQueueCount > maxQueueSize):
                maxQueueSize = carQueueCount
            
            if __debug__:
                print(f"{env.now:.2f}: {name} joined the queue. Current queue size: {carQueueCount} cars.")
            
            ## wait until first spot opens up
            while not carLoop.isSpotFree(firstLoadingUnloadingSpot):
                yield env.timeout(0.05)

            # car no longer in queue
            carQueueCount -= 1

        ## car enters the loading/unloading zone
        with carLoop.spots[firstLoadingUnloadingSpot].request() as req:
            yield req
            carLoop.spotOccupants[firstLoadingUnloadingSpot] = name
            currentSpot = firstLoadingUnloadingSpot
            if __debug__:
                print(f"{env.now:.2f}: {name} entered the loading/unloading zone. Current spot: {currentSpot}, Needed Spot: {neededSpot}")

            # car moves forward
            while currentSpot >= 0:
                if currentSpot == neededSpot:
                    loadUnloadDuration = random.uniform(config["minTimeLoadUnloadMinutes"], config["maxTimeLoadUnloadMinutes"])
                    ## increase the load unload time if there is more than 1 kid
                    loadUnloadDuration *= (1.0 if numKids == 1 else 1.3)

                    # Check if the car will have a teacher talk
                    if random.random() < config["teacherTalkChance"]:
                        teacherTalks += 1
                        loadUnloadDuration += random.uniform(config["minTeacherTalkTimeMinutes"], config["maxTeacherTalkTimeMinutes"])
                        
                        if __debug__:
                            print(f"{env.now:.2f}: {name} had a teacher talk")
                        
                    yield env.timeout(loadUnloadDuration)

                    if __debug__:
                        print(f"{env.now:.2f}: {name} completed loading/unloading of {numKids} kids")

                    studentsDroppedOff += numKids

                nextSpot = currentSpot - 1
                if (nextSpot >= 0):
                    # wait for space to clear
                    while not carLoop.isSpotFree(nextSpot):
                        yield env.timeout(0.05)

                    # move forward
                    with carLoop.spots[nextSpot].request() as nextReq:
                        yield nextReq
                        carLoop.spotOccupants[nextSpot] = name
                        carLoop.spotOccupants[currentSpot] = None

                        # time to move to the next spot
                        driveDuration = random.uniform(config["minZoneMoveTimeMinutes"], config["maxZoneMoveTimeMinutes"])
                        yield env.timeout(driveDuration)

                        currentSpot = nextSpot

                        if __debug__:
                            print(f"{env.now:.2f}: {name} moved forward. Current spot: {currentSpot}")
                else:
                    # Made to exit point
                    carLoop.spotOccupants[currentSpot] = None

                    # calculate metrics for this car
                    totalTimeSpent = env.now - arrivalTime
                    carWaitTimes.append(totalTimeSpent)

                    if __debug__:
                        print(f"{env.now:.2f}: {name} exited. (Total processing time: {totalTimeSpent:.2f} mins)")

                    break
       
    ## simulate cars 
    def carGenerator(env, carLoop):
        global carQueueCount, maxQueueSize
        carCount = 0

        ## precalculate the entire car config based on remaining class rosters
        mockZoneQuotas = zoneQuotas.copy()
        ## used to stored tuples of (neededSpt, numKids)
        carRosters = [] 

        while True:
            active = [spot for spot, quota in mockZoneQuotas.items() if quota > 0]
            if not active:
                break

            #select the spot to drop off at
            neededSpot = random.choice(active)
            ## how many kids?
            maxPossibleKids = min(3, mockZoneQuotas[neededSpot])
            numKids = random.choices([1,2,3], weights=[0.8, 0.1, 0.05])[0] if maxPossibleKids == 3 else 1

            mockZoneQuotas[neededSpot] -= numKids
            carRosters.append((neededSpot, numKids))

        totalCarsNeeded = len(carRosters)

        ## split the pre-generated cars into peak vs off-peak groups
        peakCarCount = math.ceil(totalCarsNeeded * config["peakHourRatio"])
        offPeakCarCount = totalCarsNeeded - peakCarCount

        peakInterval = config["peakDurationMin"] / max(1, peakCarCount)
        offPeakInterval = config["peakStartMinute"] / max(1, offPeakCarCount) if config["peakStartMinute"] > 0 else 1.0

        if __debug__:
            print(f"Total Cars Required: {totalCarsNeeded}")
            print(f"Peak Target: {peakCarCount} cars arriving over {config['peakDurationMin']} mins (Avg every {peakInterval:.2f} mins)")

        # Early arrivals
        numEarlyCars = random.randint(config["minNumEarlyArrivers"], config["maxNumEarlyArrivers"])
        
        if __debug__:
            print(f"[Pre-Arrival] {numEarlyCars} cars are already parked outside waiting for the window to start.")

        if numEarlyCars > 0:
            carQueueCount = numEarlyCars
            maxQueueSize = carQueueCount

        for _ in range(min(numEarlyCars, len(carRosters))):
            carCount += 1
            neededSpot, numKids = carRosters.pop(0)
            env.process(carProcessing(env, f"Early Car {carCount}", carLoop, neededSpot, numKids, arrivalTime = 0.0))
            ## micro delay to ensure they register sequentially
            yield env.timeout(0.0001)

        # wait for drop off window to start
        yield env.timeout(0.1)

        ## off peak arrivals
        while env.now < config["peakStartMinute"] and carRosters:
            if len(carRosters) <= peakCarCount:
                break
            yield env.timeout(random.expovariate(1.0 / offPeakInterval))
            carCount += 1
            neededSpot, numKids = carRosters.pop(0)
            env.process(carProcessing(env, f"Off-Peak Car {carCount}", carLoop, neededSpot, numKids, arrivalTime = env.now))

        if env.now < config["peakStartMinute"]:
            yield env.timeout(config["peakStartMinute"] - env.now)

        if __debug__:
            print(f"{env.now:.2f}: -- Begin Rush --")

        while carRosters:
            carCount += 1
            neededSpot, numKids = carRosters.pop(0)
            env.process(carProcessing(env, f"Car {carCount}", carLoop, neededSpot, numKids, arrivalTime = env.now))

            if carRosters:
                yield env.timeout(random.expovariate(1.0 / peakInterval))

            
                                


    ## run the actual simulation

    ## only set a seed if we are in debug mode
    if __debug__:
        random.seed(config["randomSeed"])

    env = simpy.Environment()
    
    if __debug__:
        print("number of loading/unloading zones: " + str(numLoadingUnloadingSpots))
        print("total students: " + str(totalStudents))
        print("zone quotas: " + str(zoneQuotas))

    ## create the car loop
    carLoop = StrictSingleLaneLoadingUnloadingZone(env, numLoadingUnloadingSpots)

    ## kick off the simulation by starting the car generator process
    env.process(carGenerator(env, carLoop))
    env.run()

    
    print(f"Total Kids Processed:       {studentsDroppedOff}")
    print(f"Total Cars Spawned:         {len(carWaitTimes)}")
    print(f"Total Clear Time:           {env.now:.2f} minutes")
    print(f"Maximum Queue Size:         {maxQueueSize} cars")

    if carWaitTimes:
        avgWaitTime = sum(carWaitTimes) / len(carWaitTimes)
        maxWaitTime = max(carWaitTimes)
        print(f"Average Wait Time:    {avgWaitTime:.2f} minutes")
        print(f"Max Wait Time: {maxWaitTime:.2f} minutes")
    

    
