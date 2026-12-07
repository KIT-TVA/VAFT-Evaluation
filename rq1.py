#!/usr/bin/env python3
"""
Evaluation for RQ1 (AFT vs. VAFT comparison): runs every step and writes everything into one run folder.

  1. Python environment scripts/.venv (created and filled from scripts/requirements.txt if needed)
  2. Jar sampling/build/libs/vaft-evaluation.jar (Gradle wrapper)
  3. UPPAAL (downloaded into uppaal/ unless --uppaal-bin is given)
  4. UPPAAL analysis of all AFTs and all VAFTs (jar, -t COMPARISON)
  5. Comparison table and confidence interval plot (scripts/ex1_parse_data.py)

    python rq1.py --key <UPPAAL license key>
    python rq1.py --key <key> --models <folder with AFTs/ and VAFTs/>
    python rq1.py --evaluation-only        only step 5 on the logs of the paper (data/rq1/results/), no UPPAAL

The AFTs and VAFTs of RQ1 are modeled by hand (nothing is generated): UPPAAL projects in <models>/AFTs/ and
<models>/VAFTs/; an AFT and the VAFT of the same configuration have the same file name.
Results: data/rq1/runs/<date-time>/ (logs/, comparison-aft-vaft.tsv, disruption-probability-plot.pdf).
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'tools'))
import pipeline  # noqa: E402

RQ1_DIR = pipeline.DATA_DIR / 'rq1'
PINNED_AFT_LOG = RQ1_DIR / 'results' / 'AFT-log-pinned.txt'
PINNED_VAFT_LOG = RQ1_DIR / 'results' / 'VAFT-log-pinned.txt'


def parse_arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pipeline.add_common_arguments(parser)
    parser.add_argument('--models', type=pathlib.Path, default=RQ1_DIR / 'samples',
                        help=f'folder with the hand-made AFTs/ and VAFTs/ (default: '
                             f'{pipeline.display(RQ1_DIR / "samples")})')
    parser.add_argument('--output', type=pathlib.Path,
                        help=f'run folder (default: {pipeline.display(RQ1_DIR / "runs")}/<date-time>)')
    parser.add_argument('--evaluation-only', action='store_true',
                        help=f'only run ex1_parse_data.py on {pipeline.display(PINNED_AFT_LOG)} and '
                             f'{pipeline.display(PINNED_VAFT_LOG)} (no Java, no UPPAAL, no key needed)')
    return parser


def run_pipeline(args) -> None:
    run_dir = (args.output or RQ1_DIR / 'runs' / pipeline.timestamp()).resolve()
    if run_dir.exists() and any(run_dir.iterdir()):
        raise pipeline.PipelineError(f'{run_dir} is not empty, choose another --output')

    if args.evaluation_only:
        for log in (PINNED_AFT_LOG, PINNED_VAFT_LOG):
            if not log.is_file():
                raise pipeline.PipelineError(f'{log} not found')
        python = pipeline.setup_venv()
        run_dir.mkdir(parents=True, exist_ok=True)
        compare(python, PINNED_AFT_LOG, PINNED_VAFT_LOG, run_dir, args.show_plots)
        return

    models = args.models.resolve()
    missing = [folder for folder in ('AFTs', 'VAFTs') if not any((models / folder).glob('*.xml'))]
    if missing:
        raise pipeline.PipelineError(f'No UPPAAL projects (*.xml) in {" and ".join(str(models / m) for m in missing)}; '
                                     f'use --models <folder with AFTs/ and VAFTs/>')

    key = pipeline.require_key(args)
    python = pipeline.setup_venv()
    java = pipeline.find_java()
    pipeline.build_jar(java, args.skip_build)
    uppaal_bin = pipeline.setup_uppaal(args.uppaal_bin, args.uppaal_archive)

    run_dir.mkdir(parents=True, exist_ok=True)
    pipeline.info(f'Run folder: {pipeline.display(run_dir)}')

    pipeline.step('UPPAAL analysis of the AFTs and VAFTs')
    log_dir = run_dir / 'logs'
    pipeline.run_jar(java, ['-t', 'COMPARISON', '-p', uppaal_bin, '-k', key, '-u', models, '-l', log_dir,
                            *pipeline.jar_options(args)], key=key)
    aft_log = pipeline.newest(log_dir, 'AFT-*-log.txt')
    vaft_log = pipeline.newest(log_dir, 'VAFT-*-log.txt')

    compare(python, aft_log, vaft_log, run_dir, args.show_plots)


def compare(python, aft_log: pathlib.Path, vaft_log: pathlib.Path, run_dir: pathlib.Path, show_plots: bool) -> None:
    pipeline.step('Comparison (scripts/ex1_parse_data.py)')
    pipeline.run_script(python, 'ex1_parse_data.py', [
        '--aft-log', aft_log, '--vaft-log', vaft_log,
        '--plot', run_dir / 'disruption-probability-plot.pdf',
        '--tsv', run_dir / 'comparison-aft-vaft.tsv'], show_plots)
    pipeline.step('Done')
    pipeline.info(f'Results in {pipeline.display(run_dir)}')


if __name__ == '__main__':
    pipeline.main(run_pipeline, parse_arguments())
