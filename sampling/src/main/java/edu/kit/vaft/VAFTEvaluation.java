package edu.kit.vaft;

import java.io.IOException;
import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;

import de.ovgu.featureide.fm.core.base.IFeatureModel;
import de.ovgu.featureide.fm.core.configuration.Configuration;
import edu.kit.vaft.VAFTSampler.VerifytaSettings;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(name = "vaft-evaluation", versionProvider = VAFTEvaluation.Version.class, mixinStandardHelpOptions = true,
        sortOptions = false,
        description = "Variability-Aware Fault Trees with UPPAAL: AFT/VAFT comparison and configuration sampling")
public class VAFTEvaluation implements Callable<Integer> {

    enum ExperimentType { COMPARISON, SAMPLING }

    /** The version from the jar manifest (build.gradle), "dev" when not run from the jar. */
    static class Version implements CommandLine.IVersionProvider {
        static String get() {
            String version = VAFTEvaluation.class.getPackage().getImplementationVersion();
            return version != null ? version : "dev";
        }

        @Override
        public String[] getVersion() {
            return new String[]{"vaft-evaluation " + get()};
        }
    }

    /** Only uniform random sampling is left; the option is kept so existing command lines keep working. */
    enum SamplingAlgorithm { RANDOM }

    private static final String COMPARISON_STATISTICAL_VALUE = "0.0003";
    private static final String SAMPLING_STATISTICAL_VALUE = "0.0005";

    @Option(names = {"-t", "--type"}, required = true, order = 0,
            description = "Experiment type: ${COMPLETION-CANDIDATES}")
    private ExperimentType experimentType;

    // Common options -------------------------------------------------------------------------------------------------

    @Option(names = {"-p", "--uppaal-path"}, required = true, order = 1,
            description = "UPPAAL bin folder containing verifyta")
    private Path uppaalPath;

    @Option(names = {"-k", "--license-key"}, required = true, order = 2,
            description = "UPPAAL license key, renewed before every UPPAAL run")
    private String licenseKey;

    @Option(names = {"-l", "--log-path"}, order = 3,
            description = "Folder for the log files (default: current folder)")
    private Path logPath = Paths.get(".");

    @Option(names = {"-j", "--threads"}, order = 4,
            description = "Number of parallel UPPAAL runs (default: number of cores - 4, at least 1)")
    private Integer threads;

    @Option(names = "--alpha", order = 5,
            description = "verifyta --alpha (default: " + COMPARISON_STATISTICAL_VALUE + " for comparison, "
                    + SAMPLING_STATISTICAL_VALUE + " for sampling)")
    private String alpha;

    @Option(names = "--epsilon", order = 6,
            description = "verifyta --epsilon (default: " + COMPARISON_STATISTICAL_VALUE + " for comparison, "
                    + SAMPLING_STATISTICAL_VALUE + " for sampling)")
    private String epsilon;

    @Option(names = "--uppaal-seed", order = 7, description = "verifyta --seed (default: ${DEFAULT-VALUE})")
    private long uppaalSeed = 0;

    @Option(names = "--histogram-bar-width", order = 8,
            description = "verifyta --histogram-bar-width (default: ${DEFAULT-VALUE})")
    private int histogramBarWidth = 5;

    @Option(names = "--dry-run", order = 9,
            description = "Prepare everything but do not run UPPAAL: comparison only lists the projects; sampling "
                    + "writes the UPPAAL projects and the configuration file (with the settings), but no log")
    private boolean dryRun;

    // Comparison options ---------------------------------------------------------------------------------------------

    @Option(names = {"-u", "--uppaal-projects-path"}, order = 10,
            description = "Comparison: folder with the subfolders AFTs and VAFTs")
    private Path uppaalProjectsPath;

    // Sampling options -----------------------------------------------------------------------------------------------

    @Option(names = {"-n", "--project"}, order = 20,
            description = "Sampling: the project to sample, one of BreakIn, Pipeline, BodyComfortSystem")
    private String project;

    @Option(names = {"-f", "--featureide-path"}, order = 21,
            description = "Sampling: FeatureIDE workspace with one folder per feature model")
    private Path featureIDEPath;

    @Option(names = {"-i", "--unsampled-path"}, order = 22,
            description = "Sampling: folder with the unsampled VAFTs <project>_sample.xml")
    private Path unsampledPath;

    @Option(names = {"-s", "--sampled-path"}, order = 23,
            description = "Sampling: folder for the created UPPAAL projects")
    private Path sampledPath;

    @Option(names = {"-c", "--configurations"}, order = 24,
            description = "Sampling: use the configurations of this file instead of sampling new ones "
                    + "(one configuration per line, features separated by commas; log files work too)")
    private Path configurationsFile;

    @Option(names = {"-e", "--existing"}, order = 25,
            description = "Sampling: run the existing UPPAAL projects <project>_random_<n>.xml of -s/--sampled-path "
                    + "instead of creating them (e.g. after --dry-run); their configurations are read from the files")
    private boolean existing;

    @Option(names = "--seed", order = 26,
            description = "Sampling: seed for sampling new configurations (default: a new random seed, "
                    + "written to the log)")
    private Long seed;

    @Option(names = {"-sc", "--sample-count"}, order = 27,
            description = "Sampling: maximum number of configurations (default: all)")
    private int sampleCount = Integer.MAX_VALUE;

    @Option(names = {"-a", "--algorithm"}, order = 28,
            description = "Sampling: sampling algorithm, ${COMPLETION-CANDIDATES} (default: ${DEFAULT-VALUE})")
    private SamplingAlgorithm samplingAlgorithm = SamplingAlgorithm.RANDOM;

    @Option(names = "--time-bound", order = 29,
            description = "Sampling: time bound of the generated queries Pr[t<=bound](...) (default: ${DEFAULT-VALUE})")
    private int timeBound = 1000;

    public static void main(String[] args) {
        System.exit(new CommandLine(new VAFTEvaluation()).setCaseInsensitiveEnumValuesAllowed(true).execute(args));
    }

    @Override
    public Integer call() throws Exception {
        String defaultValue = experimentType == ExperimentType.COMPARISON
                ? COMPARISON_STATISTICAL_VALUE : SAMPLING_STATISTICAL_VALUE;
        alpha = number("--alpha", alpha == null ? defaultValue : alpha);
        epsilon = number("--epsilon", epsilon == null ? defaultValue : epsilon);
        if (threads == null) {
            threads = Math.max(1, Runtime.getRuntime().availableProcessors() - 4);
        } else if (threads < 1) {
            throw new CommandLine.ParameterException(new CommandLine(this), "--threads must be at least 1");
        }

        System.out.println("[*] Using UPPAAL at: " + uppaalPath);
        System.out.println("[*] Writing logs to: " + logPath.toAbsolutePath());
        System.out.println("[*] alpha = " + alpha + ", epsilon = " + epsilon + ", UPPAAL seed = " + uppaalSeed
                + ", threads = " + threads);

        try {
            if (!dryRun && !verifytaFound()) {
            return 1;
        }
        return switch (experimentType) {
                case COMPARISON -> runComparison();
                case SAMPLING -> runSampling();
            };
        } catch (IOException e) {
            System.err.println("Error: " + e.getMessage());
            return 1;
        }
    }

    /** Checks that the value is a number and keeps it as written (0.0003 instead of 3.0E-4). */
    private String number(String option, String value) {
        try {
            return new BigDecimal(value).toPlainString();
        } catch (NumberFormatException e) {
            throw new CommandLine.ParameterException(new CommandLine(this), option + " is not a number: " + value);
        }
    }

    /** Stops early with a clear message if verifyta is not in the given UPPAAL bin folder. */
    private boolean verifytaFound() {
        Path verifyta = VAFTSampler.verifytaIn(uppaalPath);
        if (!Files.isRegularFile(verifyta)) {
            System.err.println("Error: verifyta not found in " + uppaalPath.toAbsolutePath()
                    + " (-p has to be the bin folder of UPPAAL)");
            return false;
        }
        return true;
    }

    private int runComparison() throws Exception {
        if (uppaalProjectsPath == null) {
            System.err.println("Error: comparison mode requires -u/--uppaal-projects-path");
            return 1;
        }

        for (String folder : List.of("AFTs", "VAFTs")) {
            if (!Files.isDirectory(uppaalProjectsPath.resolve(folder))) {
                System.err.println("Error: folder not found: " + uppaalProjectsPath.resolve(folder).toAbsolutePath());
                return 1;
            }
        }

        System.out.println("[*] ### Comparison ###");
        System.out.println("  UPPAAL Projects Path: " + uppaalProjectsPath);

        // Only the first query of every project is verified
        VAFTSampler vaftSampler = new VAFTSampler(uppaalPath, licenseKey,
                new VerifytaSettings(alpha, epsilon, uppaalSeed, histogramBarWidth, 0), threads);

        String fileName = timestamp() + "-log.txt";
        Path aftLog = logPath.resolve("AFT-" + fileName);
        Path vaftLog = logPath.resolve("VAFT-" + fileName);
        Map<String, Configuration> afts = VAFTSampler.listFolder(uppaalProjectsPath.resolve("AFTs"));
        Map<String, Configuration> vafts = VAFTSampler.listFolder(uppaalProjectsPath.resolve("VAFTs"));

        if (dryRun) {
            vaftSampler.printRun(uppaalProjectsPath.resolve("AFTs"), afts, aftLog);
            vaftSampler.printRun(uppaalProjectsPath.resolve("VAFTs"), vafts, vaftLog);
            System.out.println("[dry run] Nothing written");
            return 0;
        }

        for (String trees : List.of("AFT", "VAFT")) {
            Map<String, Object> settings = commonSettings();
            settings.put("trees", trees);
            settings.put("uppaal_projects_path", uppaalProjectsPath.resolve(trees + "s").toAbsolutePath().normalize());
            settings.put("query_index", 0);
            vaftSampler.runUPPAALProjects(uppaalProjectsPath.resolve(trees + "s"), trees.equals("AFT") ? afts : vafts,
                    trees.equals("AFT") ? aftLog : vaftLog, settings);
        }

        System.out.println("[*] Comparison completed.");
        return 0;
    }

    private int runSampling() throws Exception {
        if (project == null || featureIDEPath == null || unsampledPath == null || sampledPath == null) {
            System.err.println("Error: sampling mode requires -n/--project, -f/--featureide-path, "
                    + "-i/--unsampled-path and -s/--sampled-path");
            return 1;
        }
        if (!VAFTSampler.PROJECT_NAMES.contains(project)) {
            System.err.println("Error: unknown project " + project + ", expected one of " + VAFTSampler.PROJECT_NAMES);
            return 1;
        }
        if (existing && (configurationsFile != null || seed != null || dryRun)) {
            System.err.println("Error: -e/--existing cannot be combined with -c/--configurations, --seed or --dry-run");
            return 1;
        }
        if (configurationsFile != null && seed != null) {
            System.err.println("Error: --seed is only used for new configurations, not with -c/--configurations");
            return 1;
        }

        System.out.println("[*] ### Sampling ###");
        System.out.println("  Project: " + project);
        System.out.println("  FeatureIDE Path: " + featureIDEPath);
        System.out.println("  Unsampled Path: " + unsampledPath);
        System.out.println("  Sampled Path: " + sampledPath);

        IFeatureModel featureModel = FeatureModelReader.read(featureIDEPath, project);
        List<Configuration> allConfigurations = Configurations.all(featureModel);

        Map<String, Object> settings = commonSettings();
        settings.put("project", project);
        settings.put("time_bound", existing ? "from the existing UPPAAL projects" : timeBound);
        settings.put("all_configurations", allConfigurations.size());

        Map<String, Configuration> uppaalProjects = null;
        List<Configuration> configurations;
        if (existing) {
            uppaalProjects = limit(VAFTSampler.readUPPAALProjects(sampledPath, project, allConfigurations));
            configurations = List.copyOf(uppaalProjects.values());
            settings.put("configurations_source", "existing UPPAAL projects");
            System.out.println("  Configurations: " + configurations.size() + " from the existing UPPAAL projects");
        } else if (configurationsFile != null) {
            configurations = Configurations.read(configurationsFile, allConfigurations);
            configurations = configurations.subList(0, Math.min(sampleCount, configurations.size()));
            settings.put("configurations_source", "file");
            settings.put("configurations_file", configurationsFile.toAbsolutePath().normalize());
            System.out.println("  Configurations: " + configurations.size() + " from " + configurationsFile);
        } else {
            long usedSeed = seed != null ? seed : Configurations.newSeed();
            configurations = Configurations.randomSample(allConfigurations, sampleCount, usedSeed);
            settings.put("configurations_source", "random sample");
            settings.put("seed", usedSeed);
            settings.put("sample_count", sampleCount == Integer.MAX_VALUE ? "all" : sampleCount);
            System.out.println("  Configurations: " + configurations.size() + " of " + allConfigurations.size()
                    + ", " + samplingAlgorithm + " with seed " + usedSeed);
        }
        settings.put("configurations", configurations.size());
        settings.put("sampled_path", sampledPath.toAbsolutePath().normalize());

        String base = String.format("sampling-%s-%s", project, timestamp());
        if (configurationsFile == null) {
            // The configurations of this run, with the settings as header, so it can be repeated with -c
            Path file = logPath.resolve(base + "-configurations.txt");
            Configurations.write(configurations, file, ResultLog.settingsHeader(settings));
            System.out.println("[*] Configurations written to " + file);
        }

        if (!existing) {
            uppaalProjects = VAFTSampler.createUPPAALProjects(unsampledPath, sampledPath, project, configurations,
                    timeBound);
        }
        VAFTSampler vaftSampler = new VAFTSampler(uppaalPath, licenseKey,
                new VerifytaSettings(alpha, epsilon, uppaalSeed, histogramBarWidth, null), threads);
        Path logFile = logPath.resolve(base + "-log.txt");
        if (dryRun) {
            vaftSampler.printRun(sampledPath, uppaalProjects, logFile);
            System.out.println("[dry run] UPPAAL projects written to " + sampledPath
                    + ", run them with -e/--existing");
            return 0;
        }
        vaftSampler.runUPPAALProjects(sampledPath, uppaalProjects, logFile, settings);

        System.out.println("[*] Sampling completed.");
        return 0;
    }

    /** The first -sc/--sample-count entries. */
    private Map<String, Configuration> limit(Map<String, Configuration> projects) {
        Map<String, Configuration> limited = new LinkedHashMap<>();
        projects.entrySet().stream().limit(sampleCount).forEach(entry -> limited.put(entry.getKey(), entry.getValue()));
        return limited;
    }

    private Map<String, Object> commonSettings() {
        Map<String, Object> settings = new LinkedHashMap<>();
        settings.put("type", experimentType);
        settings.put("tool_version", Version.get());
        settings.put("started", LocalDateTime.now());
        settings.put("alpha", alpha);
        settings.put("epsilon", epsilon);
        settings.put("uppaal_seed", uppaalSeed);
        settings.put("histogram_bar_width", histogramBarWidth);
        settings.put("threads", threads);
        return settings;
    }

    private static String timestamp() {
        return LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd-HHmm"));
    }
}
