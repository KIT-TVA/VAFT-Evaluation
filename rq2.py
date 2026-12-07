#!/usr/bin/env python3
"""
Evaluation for RQ2 (sampling): runs every step and writes everything into one run folder.

  1. Python environment scripts/.venv (created and filled from scripts/requirements.txt if needed)
  2. Jar sampling/build/libs/vaft-evaluation.jar (Gradle wrapper)
  3. UPPAAL (downloaded into uppaal/ unless --uppaal-bin is given)
  4. Sample sets: data/rq2/samples/ (already in the repository) or new ones with --new-samples
  5. Per project: generate the product VAFT of every configuration and analyze all of them with UPPAAL (jar)
  6. Evaluation of the logs and sample sets (scripts/run_ex2.py)

    python rq2.py --key <UPPAAL license key>
    python rq2.py --key <key> --projects BreakIn --threads 8
    python rq2.py --evaluation-only        only step 6 on the logs of the paper (data/rq2/results/), no UPPAAL

Results: data/rq2/runs/<date-time>/ (logs/, the tables and figures of run_ex2.py, samples/ with --new-samples).
Analyzing all configurations of all projects takes long (Pipeline alone has 27776 configurations).
"""
import argparse
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'tools'))
import pipeline  # noqa: E402

RQ2_DIR = pipeline.DATA_DIR / 'rq2'
PROJECTS = ['BreakIn', 'BodyComfortSystem', 'Pipeline']


def parse_arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pipeline.add_common_arguments(parser)
    parser.add_argument('--projects', nargs='+', choices=PROJECTS, default=PROJECTS,
                        help='projects to evaluate (default: all)')
    parser.add_argument('--samples', type=pathlib.Path, default=RQ2_DIR / 'samples',
                        help=f'existing sample sets <Project>/random/ (default: {pipeline.display(RQ2_DIR / "samples")})')
    parser.add_argument('--new-samples', action='store_true',
                        help='create new sample sets in the run folder instead of using --samples')
    parser.add_argument('--sample-seed', help='base seed for --new-samples (default: a new random seed)')
    parser.add_argument('--output', type=pathlib.Path,
                        help=f'run folder (default: {pipeline.display(RQ2_DIR / "runs")}/<date-time>)')
    parser.add_argument('--keep-uppaal-projects', action='store_true',
                        help='keep the generated UPPAAL projects in the run folder (default: deleted after the '
                             'analysis, they can be recreated from the configurations file next to the log)')
    parser.add_argument('--no-plots', action='store_true', help='skip the boxplots')
    parser.add_argument('--evaluation-only', action='store_true',
                        help=f'only run the evaluation scripts on the logs in {pipeline.display(RQ2_DIR / "results")} '
                             f'(no Java, no UPPAAL, no key needed)')
    return parser


def run_pipeline(args) -> None:
    python = pipeline.setup_venv()
    plot_options = ['--no-plots'] if args.no_plots else []

    if args.evaluation_only:
        results = RQ2_DIR / 'results'
        pipeline.step(f'Evaluation of {pipeline.display(results)}')
        pipeline.run_script(python, 'run_ex2.py', ['--data-dir', results, *plot_options], args.show_plots)
        return

    key = pipeline.require_key(args)
    java = pipeline.find_java()
    pipeline.build_jar(java, args.skip_build)
    uppaal_bin = pipeline.setup_uppaal(args.uppaal_bin, args.uppaal_archive)

    run_dir = (args.output or RQ2_DIR / 'runs' / pipeline.timestamp()).resolve()
    if run_dir.exists() and any(run_dir.iterdir()):
        raise pipeline.PipelineError(f'{run_dir} is not empty, choose another --output')
    run_dir.mkdir(parents=True, exist_ok=True)
    pipeline.info(f'Run folder: {pipeline.display(run_dir)}')

    # Sample sets
    pipeline.step('Sample sets')
    if args.new_samples:
        samples = run_dir / 'samples'
        seed_options = ['--seed', args.sample_seed] if args.sample_seed else []
        pipeline.run_jar(java, ['-f', pipeline.FEATURE_MODELS, '-o', samples, '-n', ','.join(args.projects),
                                *seed_options], main_class='edu.kit.vaft.ConfigSampler')
    else:
        samples = args.samples.resolve()
        missing = [project for project in args.projects if not (samples / project / 'random').is_dir()]
        if missing:
            raise pipeline.PipelineError(f'No sample sets for {", ".join(missing)} in {samples} '
                                         f'(expected <Project>/random/); use --new-samples to create them')
        pipeline.info(f'Using the sample sets in {pipeline.display(samples)}')

    # UPPAAL analysis of all configurations, one project after the other
    logs = []
    for project in args.projects:
        pipeline.step(f'Product VAFTs and UPPAAL analysis: {project}')
        log_dir = run_dir / 'logs' / project
        uppaal_projects = run_dir / 'uppaal_projects' / project
        pipeline.run_jar(java, ['-t', 'SAMPLING', '-p', uppaal_bin, '-k', key, '-n', project,
                                '-f', pipeline.FEATURE_MODELS, '-i', pipeline.SAMPLE_VAFTS,
                                '-s', uppaal_projects, '-l', log_dir, *pipeline.jar_options(args)], key=key)
        log = pipeline.newest(log_dir, f'sampling-{project}-*-log.txt')
        logs.append(f'{project}={log}')
        pipeline.info(f'Log: {pipeline.display(log)}')
        if not args.keep_uppaal_projects:
            shutil.rmtree(uppaal_projects, ignore_errors=True)
    if not args.keep_uppaal_projects:
        shutil.rmtree(run_dir / 'uppaal_projects', ignore_errors=True)

    # Evaluation
    pipeline.step('Evaluation (scripts/run_ex2.py)')
    log_options = [option for log in logs for option in ('--log', log)]
    pipeline.run_script(python, 'run_ex2.py', ['--data-dir', run_dir, '--samples-dir', samples, *log_options,
                                               *plot_options], args.show_plots)

    pipeline.step('Done')
    pipeline.info(f'Results in {pipeline.display(run_dir)}')


if __name__ == '__main__':
    pipeline.main(run_pipeline, parse_arguments())
