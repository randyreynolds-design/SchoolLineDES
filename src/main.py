from pathlib import Path

import tomllib
import tomlkit

from simulation import runSimulation

def main() -> None:
    
    # Gets the directory where this script is saved
    script_dir = Path(__file__).parent 

    ## read in the school configuration file
    config_file_with_path = script_dir / "config.toml"
    with open(config_file_with_path, "rb") as f:
        config = tomllib.load(f)

    ## Read in the scenarios configuration file
    scenarios_file_with_path = script_dir / "scenarios.toml"
    with open(scenarios_file_with_path, "rb") as f:
        scenarios = tomllib.load(f)
    
    if __debug__:
        ## let the user know we're running debug mode
        print("Running in Debug Mode")

        ## print the configuration for debugging purposes
        ##print("Config:\r\n" + tomlkit.dumps(config))

    ## iterate through each scenario and run the simulation
    for currentScenario in scenarios.get("SCENARIO", []):
        if __debug__:
            print(f"Scenario {currentScenario['ID']} ({currentScenario.get('NAME', '')}): {currentScenario.get('DESCRIPTION', '')}")
        runSimulation(config, currentScenario, 42)
  

if __name__ == "__main__":
	main()
