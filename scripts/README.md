# VAFT evaluation scripts

Evaluation of the UPPAAL results for AFTs and VAFTs:

- **ex1** compares AFT and VAFT results of the same configurations.
- **ex2** analyses feature impacts and the most disruption-prone configurations under uniform random sampling, per project and across all projects.


## Setup
Requires Python 3.9 or newer (tested with 3.12). `rq1.py` and `rq2.py` in the parent folder create the virtual
environment `.venv` in this folder and install the packages automatically. By hand:
- Create a virtual environment by running `python -m venv .venv` and activate it
- Run `pip install -r requirements.txt` to install necessary packages


## Scripts
Every script prints its options with `--help` and ends with a summary of what it read, wrote and left out.

| Script | Purpose |
|---|---|
| `ex1_parse_data.py` | AFT vs. VAFT: comparison table (console, optionally TSV) and confidence interval plot |
| `run_ex2.py` | Runs the whole ex2 evaluation for all projects |
| `ex2_pr_queries.py` | Feature impacts over all configurations and per sample |
| `ex2_boxplots.py` | Deviation of the sample impacts from the impacts over all configurations: tables and boxplots |
| `ex2_top_configuration_ranks.py` | Rank of each sample's most disruption-prone configuration among all configurations |
| `ex2_combine_tables.py` | Stacks the per-project tables into an all-systems table |
| `vaft_common.py` | Shared code (no script) |


## Usage
### Experiment 1
The two logs come from one `-t COMPARISON` run of the Java sampling tool; ex1 warns if the logs were run with different settings. `--tsv` is optional.
Whether the plot also opens in a window (`SHOW_PLOT`) and the y-axis range (`Y_LIMITS`) are set at the top of the script.
Logs in the example command are the data used in the paper.

```
python.exe .\ex1_parse_data.py --aft-log ..\data\rq1\results\AFT-log-pinned.txt --vaft-log ..\data\rq1\results\VAFT-log-pinned.txt --plot ..\data\rq1\results\disruption-probability-plot.pdf --tsv ..\data\rq1\results\comparison-aft-vaft.tsv
```


### Experiment 2

#### Generating Sample Sets
The sample sets are written by `ConfigSampler` of the Java sampling tool found in `../sampling`
`java -cp build/libs/vaft-evaluation.jar edu.kit.vaft.ConfigSampler -f resources/feature_models -o data/sample_sets`.
Sample sets with sizes N/2, N/4, N/8 and N/16 for each system are already generated and can be found in `../data/rq2/samples/`.

#### Run the Evaluation

Runs the evaluation scripts for experiment 2 for all systems.
Runs ex2_pr_queries, ex2_boxplots, ex2_top_configuration_ranks and ex2_combine_tables in named order.
Data in the results folder was generated with the command

```
python .\run_ex2.py --data-dir ..\data\rq2\results\ 
```

```
data/rq2/
  results/<results file of each project>                  e.g. sampling-Pipeline-pinned.tsv
  sample/<Project>/random/<name>-<sample size>-<sample id>.txt   only sample set files in this folder
```

`--samples-dir <folder>` uses sample sets from another folder, `--log <Project>=<file>` another results log (then only the projects given with `--log` are evaluated); `rq2.py` in the parent folder uses both for its run folders.

Each step can also be run on its own with explicit paths; see `--help` of the ex2 scripts. `ex2_pr_queries.py` has to run before `ex2_boxplots.py`.

### Outputs

```
data/rq2/results/
  all_systems-random-impact_deviation_aggregated.tsv
  all_systems-random-top_configuration_ranks_aggregated.tsv
  <Project>/
    <Project>-all-configurations_impacts.tsv
    figures/feature_boxplot-<feature>.png
    random/
      <Project>-random-impact_deviation_per_feature.tsv
      <Project>-random-impact_deviation_aggregated.tsv
      <Project>-random-top_configuration_ranks_per_sample.tsv
      <Project>-random-top_configuration_ranks_aggregated.tsv
      <sample size>/<Project>-<sample size>-<sample id>_impacts.tsv
```

### Settings
Further settings are constants at the top of the scripts:
- `ex1_parse_data.py`: `SHOW_PLOT`, `Y_LIMITS`
- `ex2_boxplots.py`: `SHOW_POINTS`, `OUTPUT_FORMAT`, `ONLY_FEATURES`, `DEVIATION_DECIMALS`
- `ex2_top_configuration_ranks.py`: `DENSE_RANKING` (dense "1223" or competition "1224" ranking of ties)
