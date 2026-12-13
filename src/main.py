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

    ## get the drop-off/loading/unloading windows from the configuration
    windows = config.get("WINDOWS", [])

    ## Read in the scenarios configuration file
    scenarios_file_with_path = script_dir / "scenarios.toml"
    with open(scenarios_file_with_path, "rb") as f:
        scenarios = tomllib.load(f)

    if __debug__:
        ## let the user know we're running debug mode
        print("Running in Debug Mode")

    ## run the simulation for the scenarios using the windows defined
    runSimulation(config, windows, scenarios)

if __name__ == "__main__":
	main()
