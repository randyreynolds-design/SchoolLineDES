import simpy
import random


## TOTAL_STUDENTS = sum(zoneQuotas.values())
studentsDroppedOff = 0

## queue initialization
carQueueCount = 0
maxQueueSize = 0

## list of car wait times
carWaitTimes = []

def runSimulation(config):
    ## run simulation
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
    def carProcessing(env, name, carLoop, neededSpots, arrivalTime = None):
        ## model a car arriving at school and track it through process
        global studentsDroppedOff, carQueueCount, maxQueueSize

        ## car arrived
        arrivalTime = env.now
        print(f" ⚠️{env.now:.2f}: {name} arrived")

        ## if the first spot isn't open, they sit in the queue until it frees up
        if not carLoop.isSpotFree(firstLoadingUnloadingSpot):
            carQueueCount += 1
            if (carQueueCount > maxQueueSize):
                maxQueueSize = carQueueCount
            print(f" ⚠️{env.now:.2f}: {name} joined the queue. Current queue size: {carQueueCount} cars.")
            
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
            print(f" 📥{env.now:.2f}: {name} entered the loading/unloading zone. Current spot: {currentSpot}, Needed Spot: {neededSpots}")

            # car moves forward
            while currentSpot >= 0:
                if currentSpot in neededSpots:
                    ##loadUnloadDuration = random.uniform(config["minTimeLoadUnloadSeconds"], config["maxTimeLoadUnloadSeconds"])
                    loadUnloadDuration = random.uniform(config["minTimeLoadUnloadMinutes"], config["maxTimeLoadUnloadMinutes"])

                    # Check if the car will have a teacher talk
                    if random.random() < config["teacherTalkChance"]:
                        talkDuration = random.uniform(config["minTeacherTalkTimeMinutes"], config["maxTeacherTalkTimeMinutes"])
                        yield env.timeout(talkDuration)
                        print(f" 📞{env.now:.2f}: {name} had a teacher talk")
                        loadUnloadDuration += talkDuration

                    yield env.timeout(loadUnloadDuration)
                    print(f" 📥{env.now:.2f}: {name} completed loading/unloading")
                    studentsDroppedOff += 1

                nextSpot = currentSpot - 1
                if (nextSpot >= 0):
                    # wait for space to clear
                    while not carLoop.isSpotFree(nextSpot):
                        yield env.timeout(0.10)

                    # move forward
                    with carLoop.spots[nextSpot].request() as nextReq:
                        yield nextReq
                        carLoop.spotOccupants[nextSpot] = name
                        carLoop.spotOccupants[currentSpot] = None

                        # time to move to the next spot
                        driveDuration = random.uniform(config["minZoneMoveTimeMinutes"], config["maxZoneMoveTimeMinutes"])
                        yield env.timeout(driveDuration)

                        currentSpot = nextSpot
                        print(f" 📥{env.now:.2f}: {name} moved forward. Current spot: {currentSpot}")
                else:
                    # Made to exit point
                    carLoop.spotOccupants[currentSpot] = None

                    # calculate metrics for this car
                    totalTimeSpent = env.now - arrivalTime
                    carWaitTimes.append(totalTimeSpent)
                    print(f"👋 {env.now:.2f}: {name} exited. (Total processing time: {totalTimeSpent:.2f} mins)")
                    break
       
    ## simulate cars 
    def carGenerator(env, carLoop):
        global carQueueCount, maxQueueSize
        carCount = 0

        # Early arrivals
        numEarlyCars = random.randint(config["minNumEarlyArrivers"], config["maxNumEarlyArrivers"])
        print(f"🌅 [Pre-Arrival] {numEarlyCars} cars are already parked outside waiting for the window to start.")

        if numEarlyCars > 0:
            carQueueCount = numEarlyCars
            maxQueueSize = carQueueCount

        for _ in range(numEarlyCars):
            activeZones = [spot for spot, quota in zoneQuotas.items() if quota > 0]
            
            if not activeZones:
                break
    
            # select number of kids per car
            numKids = min(len(activeZones), random.choices([1,2], weights=[0.9, 0.1])[0])
            neededSpots = random.sample(activeZones, numKids)

            for spot in neededSpots:
                zoneQuotas[spot] -= 1

            carCount += 1
            env.process(carProcessing(env, f"Early Car {carCount}", carLoop, neededSpots, arrivalTime = 0.0))
            ## micro delay to ensure they register sequentially
            yield env.timeout(0.0001)

        # wait for drop off window to start
        yield env.timeout(0.1)

        # Normal Arrivals
        while True:
            activeZones = [spot for spot, quota in zoneQuotas.items() if quota > 0]
            if not activeZones:
                break

            # wait for interval for on time cars to start
            yield env.timeout(random.expovariate(1.0 / config["averageArrivalIntervalMinutes"]))

            # recheck quotas after early arrivals
            activeZones = [spot for spot, quota in zoneQuotas.items() if quota > 0]
            if not activeZones:
                break
    
            # select number of kids per car
            numKids = min(len(activeZones), random.choices([1,2], weights=[0.9, 0.1])[0])
            neededSpots = random.sample(activeZones, numKids)

            for spot in neededSpots:
                zoneQuotas[spot] -= 1

            carCount += 1
            env.process(carProcessing(env, f"Car {carCount}", carLoop, neededSpots))
            
                                


    ## run the actual simulation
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
    

    
