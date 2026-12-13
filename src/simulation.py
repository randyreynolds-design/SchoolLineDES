import csv
from os import name
from collections import defaultdict
from turtle import write
import simpy
import random
import math


# TOTAL_STUDENTS = sum(zoneQuotas.values())
studentsDroppedOff = 0
teacherTalks = 0

pendingEarlyByWindow = defaultdict(int)

# queue initialization
carQueueCount = 0
maxQueueSize = 0

# queue of cars
carQueue = []

# list of car wait times
carWaitTimes = []

scenarioCarWaitTimes = []
scenarioMaxQueueSize = 0

# overall metrics across scenarios and runs
overallCarWaitTimes = []
overallMaxQueueSize = 0

# holds data for each of the vehicles
carRecords = [] 

# Global variable to track the active window ID
activeWindowId = None
openedWindows = set()

pendingEarlyEntries = 0

def runSimulation(config, windows, scenarios):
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
            self.layout = layout
            self.spots = [simpy.Resource(self.env, capacity=1) for _ in range(len(layout))]
            self.spotOccupants = [None] * len(layout)
            self.targetSpot = {}

        def isSpotFree(self, spotIndex):
            return self.spotOccupants[spotIndex] is None

        def formatLoopState(self):
            parts = []
            for idx, label in enumerate(self.layout):
                occupant = self.spotOccupants[idx]
                if occupant:
                    target = self.targetSpot.get(occupant, "NONE")
                    parts.append(f"[{idx}] : {occupant}(->{target})")
                else:
                    parts.append(f"[{idx}] : EMPTY")
            return " | ".join(parts)            

        def printLoopState(self, eventMsg=""):
            prefix = f"{self.env.now:.2f}: "
            suffix = f" ({eventMsg})" if eventMsg else ""
            print(f"{prefix}[----] = {self.formatLoopState()}{suffix}")

    def getLoadUnloadDuration(spot, rng):
        if spot in classroomQuotas:
            loadUnloadTime = config["AVG_ROOM_LOAD_UNLOAD_DURATION_MIN"][spot]
            if __debug__:
                print(f"Getting load/unload duration for spot {spot} -> {loadUnloadTime}")
            return loadUnloadTime
        return 0


    # what happens when a car arrives            
    def carProcessing(env, 
                      rng, 
                      scenario, 
                      executionRun,
                      carID, 
                      arrivalBlock, 
                      carLoop, 
                      neededSpot, 
                      numKids, 
                      assignedWindowId, 
                      assignedWindowName, 
                      initialArrivalTime, 
                      isReloop = False, 
                      isFirstW1 = False, 
                      isEarly = False):
        # model a car arriving at school and track it through process
        global studentsDroppedOff, carQueueCount, maxQueueSize, teacherTalks
        global pendingEarlyEntries
        global overallWaitTimes
        global overallMaxQueueSize
        global scenarioCarWaitTimes
        global scenarioMaxQueueSize

        # car arrived
        if not isReloop and __debug__:
            print(f"{initialArrivalTime:.2f}: {carID} arrived")

        # 1. if the first spot isn't open, wait in the queue until it frees up
        def canEnterQueueNow():
            if not carLoop.isSpotFree(firstLoadingUnloadingSpot):
                return False
            if not isEarly and pendingEarlyByWindow[assignedWindowId] > 0:
                return False
            if carQueue and carQueue[0] != carID:
                return False
            return True 

        if not canEnterQueueNow():
            if carID not in carQueue:
                carQueue.append(carID)
                carQueueCount = len(carQueue)
                if (carQueueCount > maxQueueSize):
                    maxQueueSize = carQueueCount
                    if (maxQueueSize > scenarioMaxQueueSize):
                        scenarioMaxQueueSize = maxQueueSize
                    if (maxQueueSize > overallMaxQueueSize):
                        overallMaxQueueSize = maxQueueSize
                    if __debug__:
                        print("\n++++++++++++++++++++++++++++++++")
                        print(f"{initialArrivalTime:.2f}: Queue size exceeded max. Updated Queue Size ({carQueueCount}): {carQueue}")
                        print("++++++++++++++++++++++++++++++++\n")

                if __debug__:
                    print(f"{initialArrivalTime:.2f}: {carID} joined the queue. Current queue size: {carQueueCount} cars. -> {carQueue}")

            while not canEnterQueueNow():
                yield env.timeout(0.05)

        # car no longer in queue
        if carID in carQueue:
            carQueue.remove(carID)
        carQueueCount = len(carQueue)

        # 2. car enters the car loop and occupies the first spot
        currentReq = carLoop.spots[firstLoadingUnloadingSpot].request()
        yield currentReq
        carLoop.targetSpot[carID] = neededSpot
        carLoop.spotOccupants[firstLoadingUnloadingSpot] = carID
        if isEarly:
            pendingEarlyByWindow[assignedWindowId] = max(0, pendingEarlyByWindow[assignedWindowId] - 1)


        if __debug__:
            if not isReloop:
                print(f"{env.now:.2f}: {carID} entered the car loop at position {firstLoadingUnloadingSpot}, looking for {neededSpot}.")
                carLoop.printLoopState()
            else:
                print(f"{env.now:.2f}: {carID} re-entered the car loop at position {firstLoadingUnloadingSpot}, , looking for {neededSpot}.")
                carLoop.printLoopState()

        currentSpot = firstLoadingUnloadingSpot
        droppedSuccessfully = False

        # 3. car moves forward, spot by spot
        while currentSpot >= 0:
            if currentSpot == neededSpot:
                #if isFirstW1 and assignedWindowId not in openedWindows:
                if assignedWindowId not in openedWindows:
                    if __debug__:
                        print(f"{env.now:.2f}: {carID} (First car for window) arrived at {currentSpot} early and is waiting for Window {assignedWindowId} to open.")

                    while assignedWindowId not in openedWindows:
                        yield env.timeout(0.1)
                
                if assignedWindowId in openedWindows and not droppedSuccessfully:
                    # get the load/unload duration for this car based on the room
                    loadUnloadDuration = getLoadUnloadDuration(currentSpot, rng)

                    # increase the load unload time if there is more than 1 kid
                    loadUnloadDuration *= config["MULTIPLE_KIDS_ADJUSTMENT_FACTOR"] if numKids > 1 else 1.0

                    # record the service time for when the car reached it's spot
                    serviceTime = env.now

                    # Check if the car will have a teacher talk
                    if rng.random() < config["CHANCE_OF_TEACHER_TALK"]:
                        teacherTalks += 1
                        loadUnloadDuration += rng.uniform(config["MIN_TEACHER_TALK_TIME_MIN"], config["MAX_TEACHER_TALK_TIME_MIN"])
                        if __debug__:
                            print(f"{env.now:.2f}: {carID} had a teacher talk")
                    
                    yield env.timeout(max(0.0, loadUnloadDuration))
                    studentsDroppedOff += numKids
                    droppedSuccessfully = True

                    if __debug__:
                        print(f"{env.now:.2f}: {carID} completed loading/unloading of {numKids} kids")

            nextSpot = currentSpot - 1
            if (nextSpot >= 0):
                # check if the next spot is occupied
                carImmediatelyAhead = carLoop.spotOccupants[nextSpot] is not None
                # if there is a car immediately ahead, the time to move is assumed to be larger since
                # the car will need to wait longer to move forward due to the car ahead
                if carImmediatelyAhead:
                    driveDuration = config["MAX_ZONE_MOVE_TIME_MIN"]
                else:
                    driveDuration = config["MIN_ZONE_MOVE_TIME_MIN"]

                nextReq = carLoop.spots[nextSpot].request()
                yield nextReq

                # release the previous spot immediately when entering next spot
                carLoop.spotOccupants[currentSpot] = None
                carLoop.spots[currentSpot].release(currentReq)

                currentSpot = nextSpot
                currentReq = nextReq
                carLoop.spotOccupants[nextSpot] = carID

                if __debug__:
                    print(f"{env.now:.2f}: {carID} moved forward. Current spot: {nextSpot}")
                    carLoop.printLoopState()

                # time to move to the next spot
                #driveDuration = rng.uniform(config["MIN_ZONE_MOVE_TIME_MIN"], config["MAX_ZONE_MOVE_TIME_MIN"])
                yield env.timeout(driveDuration)

            else:
                # Made to exit point
                carLoop.targetSpot.pop(carID, None)
                carLoop.spotOccupants[currentSpot] = None
                carLoop.spots[currentSpot].release(currentReq)

                if droppedSuccessfully:
                    # calculate metrics for this car
                    exitTime = env.now
                    totalTimeSpent = exitTime - initialArrivalTime
                    totalWaitTime = serviceTime - initialArrivalTime
                    totalServiceTime = exitTime - serviceTime
                    carWaitTimes.append(totalWaitTime)
                    scenarioCarWaitTimes.append(totalWaitTime)
                    overallCarWaitTimes.append(totalWaitTime)

                    carRecords.append({
                        "ExecutionRun": executionRun,
                        "ScenarioName": scenario["NAME"],
                        "CarID": carID,
                        "ArrivalBlock": arrivalBlock,
                        "AssignedWindow": assignedWindowName,
                        # Add 1 to align because zero based is weird for some folks
                        "AssignedClassroom": carloopLayout[neededSpot],
                        "NumKids": numKids,
                        "ArrivalTime": round(initialArrivalTime, 2),
                        "ExitTime": round(exitTime, 2),
                        "WaitTime": round(totalWaitTime, 2),
                        "ServiceTime": round(totalServiceTime, 2),
                        "TimeInSystem": round(totalTimeSpent, 2),
                        "CarLoopState": carLoop.formatLoopState(),
                        "CarQueueState": ", ".join(carQueue),
                        "QueueDepthOnExit": carQueueCount
                    })

                    if __debug__:
                        print(f"{env.now:.2f}: {carID} exited. (Total processing time: {totalTimeSpent:.2f} mins)")

                else:
                    # Car was early and must circle back around
                    if __debug__:
                        print(f"{env.now:.2f}: {carID} was too early for Window {assignedWindowId}! Circling around the block...")
                
                    # Spawn the exact same car process process again, maintaining its initial arrival timestamp
                    env.process(
                        carProcessing(env, 
                                      rng,
                                      scenario,
                                      executionRun,
                                      carID, 
                                      "EARLY", 
                                      carLoop, 
                                      neededSpot, 
                                      numKids, 
                                      assignedWindowId, 
                                      assignedWindowName, 
                                      initialArrivalTime,
                                      isReloop=True, 
                                      isFirstW1=False, 
                                      isEarly=True))
                break



    def generateCarRosters(targetSpotPool, rng):
        # precalculate the entire car config based on remaining class rosters
        mockZoneQuotas = {s: classroomQuotas[s] for s in targetSpotPool if s in classroomQuotas}
        roster = []
        while True:
            active = [spot for spot, quota in mockZoneQuotas.items() if quota > 0]
            if not active:
                break

            #select the spot to drop off at
            neededSpot = rng.choice(active)

            # how many kids?
            maxPossibleKids = min(2, mockZoneQuotas[neededSpot])
            numKids = rng.choices([1,2], weights=[0.85, 0.15])[0] if maxPossibleKids == 2 else 1
            mockZoneQuotas[neededSpot] -= numKids
            roster.append((neededSpot, numKids))
        return roster


    def windowProcess(env, carLoop, windowData, windowRoster, rng, executionRun, scenario):
        global activeWindowId, ongoingWindows, pendingEarlyByWindow
        global scenarioCarWaitTimes
        global scenarioMaxQueueSize

        windowID = windowData["ID"]
        windowName = windowData["NAME"]
        startTime = next((u.get("START_MIN") for u in scenario["WINDOW"] if u["ID"] == windowID), None)
        duration = next((u.get("DURATION_MIN") for u in scenario["WINDOW"] if u["ID"] == windowID), None)

        if not windowRoster:
            return

        # arrival time for those cars showing up before the official window start time
        earlyArrivalTime = 0.0 if windowID == 1 else max(env.now, startTime - 3.0)

        # wait until the start of the early arrival period, ensuring that cars do not arrive before the designated early arrival time
        if env.now < earlyArrivalTime:
            yield env.timeout(earlyArrivalTime - env.now)

        # Early arrivers for the window
        numEarlyCars = min(rng.randint(config["MIN_NUM_EARLY_ARRIVERS"], config["MAX_NUM_EARLY_ARRIVERS"]), len(windowRoster))

        if __debug__:
                print(f"{env.now:.2f}: Window {windowID}: Injecting {numEarlyCars} early arrivals directly into the car loop.")
           
        # Queue up the early arrivals sequentially before the window opens
        for i in range(numEarlyCars):
            targetSpot, numKids = windowRoster.pop(0)
            # Mark the first car of the first window
            isFirstW1 = (windowID == 1 and i==0)  
            pendingEarlyByWindow[windowID] += 1
            env.process(
                carProcessing(env, 
                                rng, 
                                scenario, 
                                executionRun,
                                f"W{windowID}_Early_{i + 1}", 
                                "EARLY", 
                                carLoop, 
                                targetSpot, 
                                numKids, 
                                windowID, 
                                windowName,
                                earlyArrivalTime, 
                                isReloop = False, 
                                isFirstW1=isFirstW1, 
                                isEarly = True))
            # Micro-delay ensures chronological order within SimPy's scheduler
            yield env.timeout(0.0001)
            
        # Calculate the rolling interval for the remaining cars in the wave
        windowInterval = duration / len(windowRoster)

        # Wait and hold the rolling spawner until the formal window opens
        if env.now < startTime:
            yield env.timeout(startTime - env.now)

        safetyWaitTime = env.now + 0.01
        while pendingEarlyByWindow[windowID] > 0 and env.now < safetyWaitTime:
            yield env.timeout(0.02)

        activeWindowId = windowID
        openedWindows.add(windowID)

        if __debug__:
            print(f"{env.now:.2f}: --- {windowName} RUSH HOUR OPEN ---")
    
        # Stream the remaining rolling traffic for this window
        rushIndex = 0
        while windowRoster:
            rushIndex += 1
            targetSpot, numKids = windowRoster.pop(0)
            env.process(
                carProcessing(env, 
                                rng, 
                                scenario, 
                                executionRun,
                                f"W{windowID}_Car_{rushIndex}", 
                                "RUSH", 
                                carLoop, 
                                targetSpot, 
                                numKids, 
                                windowID, 
                                windowName, 
                                env.now, 
                                isReloop=False, 
                                isFirstW1=False, 
                                isEarly=False))
            if windowRoster:
                yield env.timeout(max(0.0, rng.expovariate(1.0 / windowInterval)))

        remainingWindowTime = max(0.0, (startTime + duration) - env.now)
        yield env.timeout(remainingWindowTime)
        if activeWindowId == windowID:
            activeWindowId = None

       
    # simulate cars 
    def carGenerator(env, carLoop, carRosters, windows, scenario, rng, executionRun):
        global carQueueCount, maxQueueSize, activeWindowId
        global pendingEarlyEntries
        global pendingEarlyByWindow
        global scenarioCarWaitTimes
        global scenarioMaxQueueSize
        carCount = 0
        # create a mutable copy of the car rosters to track remaining cars for each window
        remainingRoster = list(carRosters)

        # Process each window
        for window in windows:
            targetSpots = set(window.get("TARGET_SPOTS", []))

            # Build the car roster for this window and remove those cars from the remaining roster
            windowCarRoster = [item for item in remainingRoster if item[0] in targetSpots]
            remainingRoster = [item for item in remainingRoster if item[0] not in targetSpots]

            if windowCarRoster:
                env.process(
                    windowProcess(env, carLoop, window, windowCarRoster, rng, executionRun, scenario))

        yield env.timeout(0)
              

    # reset the simulation state variables
    def resetSimulationState():
        global studentsDroppedOff, carWaitTimes, carQueueCount, maxQueueSize
        global activeWindowId, openedWindows
        global pendingEarlyEntries
        global pendingEarlyByWindow

        studentsDroppedOff = 0
        carWaitTimes.clear()
        carQueueCount = 0
        maxQueueSize = 0
        activeWindowId = None
        openedWindows = set()
        pendingEarlyEntries = 0
        pendingEarlyByWindow = defaultdict(int)


    def runScenarioForSeed(carRosters, windows, scenario, seed, executionRun):
        global studentsDroppedOff, carWaitTimes, carQueueCount, maxQueueSize
        global activeWindowId, openedWindows
        global scenarioCarWaitTimes

        # reset the simulation state before running the scenario for this seed
        resetSimulationState()

        rng = random.Random(seed)

        # run the simulation environment for this scenario and seed
        env = simpy.Environment()
        carLoop = StrictSingleLaneLoadingUnloadingZone(env, carloopLayout)
        env.process(carGenerator(env, carLoop, carRosters, windows, scenario, rng, executionRun))
        env.run()

        if __debug__:
            print(f"Execution Seed:             {seed}")
            print(f"Total Kids Processed:       {studentsDroppedOff}")
            print(f"Total Cars Spawned:         {len(carWaitTimes)}")
            print(f"Total Clear Time:           {env.now:.2f} minutes")
            print(f"Maximum Queue Size:         {maxQueueSize} cars")

            if carWaitTimes:
                avgWaitTime = sum(carWaitTimes) / len(carWaitTimes)
                maxWaitTime = max(carWaitTimes)
                print(f"Average Wait Time:    {avgWaitTime:.2f} minutes")
                print(f"Max Wait Time: {maxWaitTime:.2f} minutes")

        
    ############################
    # run the actual simulation
    ############################
    if __debug__:
        print("car loop layout: " + str(carloopLayout))
        print("total students: " + str(totalStudents))
        print("classroom quotas: " + str(classroomQuotas))

    ## build the car rosters based on the windows and classroom quotas
    targetSpots = []
    windows = config.get("WINDOWS", [])
    for window in windows:
        if __debug__:
            print(f"Window ID: {window['ID']}, Name: {window.get('NAME', '')}, Target Spots: {window.get('TARGET_SPOTS', [])}")
        targetSpots.extend(window.get('TARGET_SPOTS', []))
    if __debug__:
        print(f"Target Spots for all windows: {targetSpots}")

    ## generate car roster that will be used across all scenarios and seeds
    carRosters = generateCarRosters(targetSpots, random.Random(config["MASTER_RANDOM_SEED"]))
    if __debug__:
        print(f"{len(carRosters)} Generated Cars -> {carRosters}")

    overallCarWaitTimes.clear()

    # generate the list of seeds for the simulation runs based on the master random seed
    randomGenerator = random.Random(config["MASTER_RANDOM_SEED"])
    if __debug__:
        print("****************************\nusing fixed seed\n****************************")
        seeds = [config["MASTER_RANDOM_SEED"]]
    else:
        seeds = [randomGenerator.randint(0, 1000000) for _ in range(config["NUM_SIMULATION_RUNS"])]


    ## each scenario will be run for the list of seeds, allowing us to observe how different randomizations affect the outcome of the same scenario.
    for scenario in scenarios.get("SCENARIO", []):

        # reset scenario metrics
        global scenarioMaxQueueSize
        scenarioMaxQueueSize = 0
        scenarioCarWaitTimes.clear()

        print("\n##########################################################################################################")
        print(f"Running scenario {scenario['ID']} ({scenario.get('NAME', '')}): {scenario.get('DESCRIPTION', '')}")
        print("##########################################################################################################")
        print("Runs: ", end="")
        
        ## each seed represents a 'run' of the simulation with a specific random seed, allowing us to capture different possible outcomes for the same scenario.
        for index, seed in enumerate(seeds):

            if __debug__:
                print("\n############################################################################################")
                print(f"Running simulation # {index+1} of {len(seeds)} [Seed: {seed}]")
                print("############################################################################################")

            ## run the current scenario for the current seed, capturing the outcome of this particular randomization of the simulation.
            runScenarioForSeed(carRosters, windows, scenario, seed, index+1)
            print(".", end="", flush=True)

        print("\n")

        # write scenario metrics
        print(f"Number of Execution Runs:   {len(seeds)}")
        print(f"Maximum Queue Size:         {scenarioMaxQueueSize}")

        if scenarioCarWaitTimes:
            scenarioAvgWaitTime = sum(scenarioCarWaitTimes) / len(scenarioCarWaitTimes)
            scenarioMaxWaitTime = max(scenarioCarWaitTimes)
            print(f"Average Wait Time:          {scenarioAvgWaitTime:.2f} minutes")
            print(f"Max Wait Time:              {scenarioMaxWaitTime:.2f} minutes")

        print("##########################################################################################")

    # write car records to CSV file
    csvFilename = config["OUTPUT"]["CSV_FILENAME"]
    csvHeaders = ["ExecutionRun", 
                    "ScenarioName", 
                    "CarID", 
                    "ArrivalBlock", 
                    "AssignedWindow", 
                    "AssignedClassroom", 
                    "NumKids", 
                    "ArrivalTime", 
                    "ExitTime", 
                    "WaitTime",
                    "ServiceTime",
                    "TimeInSystem", 
                    "CarLoopState", 
                    "CarQueueState",
                    "QueueDepthOnExit"]
    with open(csvFilename, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=csvHeaders)
        writer.writeheader()
        writer.writerows(carRecords)


    if __debug__:
        print("\n++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++")
        print("SUMMARY METRICS")
        print("++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++")

        print(f"Number of Execution Runs:   {len(seeds)}")
        print(f"Maximum Queue Size:         {overallMaxQueueSize}")

        if overallCarWaitTimes:
            totalAvgWaitTime = sum(overallCarWaitTimes) / len(overallCarWaitTimes)
            totalMaxWaitTime = max(overallCarWaitTimes)
            print(f"Average Wait Time:          {totalAvgWaitTime:.2f} minutes")
            print(f"Max Wait Time:              {totalMaxWaitTime:.2f} minutes")

        print("++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++\n")

    
