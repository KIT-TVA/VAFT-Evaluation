# Variability-Aware Attack-Fault-Trees Evaluation

Evaluation for the paper "Modeling Safety and Security for Configurable Systems with Variability-Aware Attack-Fault-Trees".
The Java code base is used for generating and analyzing product-VAFTs (see [sampling/README.md](sampling/README.md)).
The Python code base is used to evaluate the generated data (see [scripts/README.md](scripts/README.md)).

## Requirements

- Python 3.9+ and JDK 21+ (on the `PATH` or in `JAVA_HOME`, e.g. from [Adoptium](https://adoptium.net))
- An UPPAAL license key, free for academic use: <https://uppaal.veriaal.dk/academic.html>
- Internet access on the first run

Everything else is set up by the two scripts below (Windows, Linux and macOS; on Windows use `python` or `py`).
The key is given with `--key <key>` or the environment variable `UPPAAL_KEY`.

## Evaluation Script for RQ1

```
python3 rq1.py --key <UPPAAL key>
```

1. Creates the Python environment `scripts/.venv` (only if needed)
2. Builds the jar `sampling/build/libs/vaft-evaluation.jar`
3. Downloads UPPAAL 5.0.0 into `uppaal/` (only once)
4. Analyzes all AFTs and VAFTs with UPPAAL (Java)
5. Compares the AFTs to the VAFTs (Python, `ex1_parse_data.py`)

The AFTs and VAFTs are modeled by hand in `data/rq1/samples/AFTs/` and `data/rq1/samples/VAFTs/`
(another folder with `--models`); an AFT and the VAFT of the same configuration have the same file name.
Results: `data/rq1/runs/<date-time>/` with `logs/`, `comparison-aft-vaft.tsv` and `disruption-probability-plot.pdf`.
`--evaluation-only` only runs step 5 on the logs of the paper (`data/rq1/results/`); no Java, UPPAAL or key needed.

## Evaluation Script for RQ2
For RQ2 it is recommended to add `--evaluation-only`, as the UPPAAL analysis of all configurations can take a long time.
By default, `rq2.py` uses the sample sets in the repository (`data/rq2/samples/`), which replicate the data and results of the paper.
With `--new-samples`, new sample sets are created in the run folder; the sample sets in the repository stay unchanged.
Every run is written into a new folder.

```
python3 rq2.py --key <UPPAAL key>
```

1. Creates the Python environment `scripts/.venv` (only if needed)
2. Builds the jar
3. Downloads UPPAAL 5.0.0 into `uppaal/` (only once)
4. Uses the sample sets in `data/rq2/samples/`, or creates new ones with `--new-samples` (Java)
5. Per project: generates the product VAFT of every configuration and analyzes all of them with UPPAAL (Java)
6. Evaluates the logs and sample sets (Python, `run_ex2.py`)

Results: `data/rq2/runs/<date-time>/` with `logs/<Project>/` and the tables and figures of `run_ex2.py`.
Pipeline alone has 27776 configurations; `--projects BodyComfortSystem` runs a single project.
`--evaluation-only` only runs step 6 on the logs of the paper (`data/rq2/results/`).

## Options

`python3 rq1.py --help` and `python3 rq2.py --help` list all options, e.g. `--threads`, `--uppaal-bin` for an
installed UPPAAL or `--skip-build` to use the existing jar.
UPPAAL is free for academic use only, see <https://uppaal.org/downloads/>.