# VAFT evaluation

Evaluation of Variability-Aware Fault Trees (VAFTs) with UPPAAL. The Java tool has two experiments:

* **comparison**: runs UPPAAL on every AFT and every VAFT (both modeled by hand) and writes one log file each.
* **sampling**: creates one UPPAAL project per configuration of a VAFT, runs UPPAAL on all of them and writes one
  log file per project.

The Python scripts in `scripts/` read these log files (see [scripts/README.md](scripts/README.md)).

Typical workflow:

1. `ConfigSampler`: sample sets for ex2 (once per project, see below)
2. `-t SAMPLING` per project and `-t COMPARISON`: UPPAAL runs, one log each
3. `scripts/`: ex1 on the comparison logs, ex2 on the sampling logs and the sample sets

## Build

Requires a JDK 21 or newer; the Gradle wrapper downloads Gradle itself.

```
./gradlew shadowJar          # -> build/libs/vaft-evaluation.jar (gradlew.bat on Windows)
```

`./gradlew build` builds the same jar. It is executable (`java -jar`) and contains all dependencies; no other jar
is built. The scripts `rq1.py` and `rq2.py` in the parent folder build it automatically. FeatureIDE and the libraries it needs are in `libs/` (not on Maven Central).
`java -jar build/libs/vaft-evaluation.jar --version` prints the version from `build.gradle`; it is also written
to every log (`tool_version`).

## Run

`-p` is the UPPAAL `bin` folder (the one containing `verifyta`, `verifyta.exe` on Windows), `-k` the UPPAAL license key (renewed before every
UPPAAL run). All paths may be relative. `--help` lists all options.

```
J="java -jar build/libs/vaft-evaluation.jar"

# Comparison: <projects>/AFTs/*.xml and <projects>/VAFTs/*.xml
$J -t COMPARISON -p <uppaal>/bin -k <key> -u <projects> -l <logs>
#   -> AFT-<date>-log.txt, VAFT-<date>-log.txt

# Sampling one project with new random configurations
$J -t SAMPLING -p <uppaal>/bin -k <key> -n BreakIn \
   -f resources/feature_models -i resources/SampleVAFTs -s <sampled> -l <logs> [--seed 42] [-sc 100]
#   -> sampling-BreakIn-<date>-log.txt
#      sampling-BreakIn-<date>-configurations.txt   (the configurations of the run, reusable with -c)

# Sampling one project with existing configurations (configuration file, sample set file or sampling log)
$J -t SAMPLING -p <uppaal>/bin -k <key> -n BreakIn \
   -f resources/feature_models -i resources/SampleVAFTs -s <sampled> -l <logs> -c <configurations file>

# Only prepare (UPPAAL projects and configurations file; no UPPAAL run, no log) ...
$J -t SAMPLING ... -n BreakIn --seed 42 --dry-run
# ... and later run the prepared UPPAAL projects of -s (configurations are read from the files)
$J -t SAMPLING ... -n BreakIn -e
```

The log and the configurations file go into the log folder (`-l`); the configurations file is not written with
`-c`. `--dry-run` also works for the comparison; it then only lists what would be run and writes nothing.

Common options: `-j/--threads` (default: cores - 4), `--alpha`, `--epsilon` (default: 0.0003 for comparison,
0.0005 for sampling), `--uppaal-seed` (default 0), `--histogram-bar-width` (default 5), `--dry-run`.
Sampling only: `--time-bound` (default 1000) of the generated `Pr[t<=1000](...)` queries, `-sc` (maximum number
of configurations), `-a RANDOM` (the only algorithm, accepted for older command lines).
The comparison only verifies the first query of every UPPAAL project.

Without `--seed` a new seed is drawn and written to the log. Configuration files contain one configuration per
line, the selected features separated by commas; lines starting with `#` are ignored. `-c` also reads log files.

### Log format

Logs describe themselves: the settings of the run come first as `# key=value` lines, then tab separated columns
with one row per query of an UPPAAL project. The last lines (`# finished=...`) are only written if the run
completed, so an aborted run can be recognized.

```
# vaft_log_format=1
# type=SAMPLING
# alpha=0.0005
# epsilon=0.0005
# seed=42
# ...
uppaal_project  time_ms  features  query  runs_successful  runs_total  probability_lower  probability_upper  confidence  histogram_start  histogram_stop  mean  histogram_steps  histogram_counts
BreakIn_random_1.xml  44  BreakIn,Door,FrontDoor  Pr[t<=1000](<>top_event.Goal)  8  1000  0.003  0.013  95% CI  6  909  270.2  5  6 4 8 8 4
# finished=2026-12-01T11:30:00
# uppaal_projects=20
```

The configurations file of a run starts with the same settings lines. `features` is empty in comparison logs.
The scripts only read this format; convert logs of the old `|` format once with `scripts/convert_log_to_tsv.py`.

### Sample sets for the ex2 scripts

```
java -cp build/libs/vaft-evaluation.jar edu.kit.vaft.ConfigSampler \
     -f resources/feature_models -o data/sample_sets [-n BreakIn,Pipeline] [--seed 7] [--samples 50] [-d 2,4,8,16]
```

Options: `-n` projects, `--seed` base seed, `--samples` samples per sample size (default 50), `-d` denominators: sample
size = all configurations / denominator (default 2,4,8,16; denominators that give the same size again are
skipped).

Writes `<output>/<Project>/random/randomSampling-N<size>-<id>.txt` and the seed of every sample to
`<output>/<Project>/random-sampling-seeds.tsv`. Every sample has its own seed, derived from the base seed. A single
sample can be recreated with `-t SAMPLING -n <Project> --seed <sample seed> -sc <size>`. Existing sample sets are only
replaced with `--overwrite`.

### Docker

```
docker build -t vaft-evaluation .
docker run -d --name vaft vaft-evaluation
docker exec -it vaft java -jar app.jar -t SAMPLING -p /opt/uppaal/bin -k <key> \
     -n BreakIn -f FeatureModels -i SampleVAFTs -s SampledVAFTs -l logs
docker cp vaft:/app/logs ./logs      # copy the logs out of the container
```

The image builds the jar with the Gradle wrapper and contains UPPAAL 5.0.0, the feature models and the VAFTs.
The comparison needs the AFT and VAFT folders in the container, e.g. with `docker cp` or a volume (`-v`).

## Scripts

Python 3.9 or newer:

```
pip install -r scripts/requirements.txt
```

The scripts, their options and the expected folder layout (`data/`) are described in
[scripts/README.md](scripts/README.md).
