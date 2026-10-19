from pathlib import Path

import tomllib
import tomlkit

from simulation import runSimulation

def main() -> None:
    
    # Gets the directory where this script is saved
    script_dir = Path(__file__).parent 

    ## read in the configuration file
    config_file_with_path = script_dir / "config.toml"
    with open(config_file_with_path, "rb") as f:
        config = tomllib.load(f)

    
    if __debug__:
        ## let the user know we're running debug mode
        print("Running in Debug Mode")

        ## print the configuration for debugging purposes
        ##print("Config:\r\n" + tomlkit.dumps(config))

    runSimulation(config, "run1")
   

if __name__ == "__main__":
	main()
