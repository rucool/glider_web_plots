# glider web plots
Generate real-time plots of glider data for the [RU-COOL glider operations website](https://marine.rutgers.edu/cool/data/gliders/deployments/).

## Installation

Clone the repository

`git clone https://github.com/rucool/glider_web_plots.git`

Change your current working directory to the location that you downloaded the repo

`cd glider_web_plots`

Create conda environment from the included environment.yml file

`conda env create -f environment.yml`

Once the environment is done building, activate the environment

`conda activate gwp`

Install the toolbox to the conda environment from the root directory of the glider web plots toolbox

`pip install .`

The toolbox should now be installed to your conda environment
