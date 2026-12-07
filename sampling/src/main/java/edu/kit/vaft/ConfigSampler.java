package edu.kit.vaft;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Set;
import java.util.List;
import java.util.concurrent.Callable;

import de.ovgu.featureide.fm.core.configuration.Configuration;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

/**
 * Writes the sample sets read by the ex2 scripts: for every denominator d, a number of random samples with
 * (number of configurations / d) configurations each, as
 * &lt;output&gt;/&lt;project&gt;/random/randomSampling-N&lt;size&gt;-&lt;id&gt;.txt (one configuration per line,
 * selected features separated by commas).
 * <p>
 * Every sample gets its own seed, derived from the base seed, the project, the sample size and the sample id. The
 * seeds are written to &lt;output&gt;/&lt;project&gt;/random-sampling-seeds.tsv (outside the folder of the sample
 * sets, which the scripts read completely). A single sample can be recreated with
 * {@code vaft-evaluation -t SAMPLING -n <project> --seed <sample seed> -sc <size>}.
 * <pre>
 * java -cp vaft-evaluation-all.jar edu.kit.vaft.ConfigSampler -f resources/feature_models -o data/sample_sets
 * </pre>
 */
@Command(name = "config-sampler", mixinStandardHelpOptions = true, sortOptions = false,
        description = "Writes random sample sets of configurations for the ex2 evaluation scripts")
public class ConfigSampler implements Callable<Integer> {

    private static final String SAMPLE_FOLDER = "random";
    private static final String SEED_FILE = "random-sampling-seeds.tsv";

    @Option(names = {"-f", "--featureide-path"}, required = true,
            description = "FeatureIDE workspace with one folder per feature model")
    private Path featureIDEPath;

    @Option(names = {"-o", "--output"}, required = true, description = "Folder for the sample sets")
    private Path outputPath;

    @Option(names = {"-n", "--project"}, split = ",",
            description = "Projects, comma separated or repeated (default: ${DEFAULT-VALUE})")
    private List<String> projects = VAFTSampler.PROJECT_NAMES;

    @Option(names = {"-d", "--denominators"}, split = ",",
            description = "Sample size = all configurations / denominator (default: ${DEFAULT-VALUE})")
    private List<Integer> denominators = List.of(2, 4, 8, 16);

    @Option(names = "--samples", description = "Samples per sample size (default: ${DEFAULT-VALUE})")
    private int samplesPerSize = 50;

    @Option(names = "--seed", description = "Base seed (default: a new random seed, written to the seed file)")
    private Long seed;

    @Option(names = "--overwrite", description = "Overwrite existing sample sets")
    private boolean overwrite;

    public static void main(String[] args) {
        System.exit(new CommandLine(new ConfigSampler()).execute(args));
    }

    @Override
    public Integer call() throws Exception {
        for (String project : projects) {
            if (!VAFTSampler.PROJECT_NAMES.contains(project)) {
                System.err.println("Error: unknown project " + project + ", expected one of " + VAFTSampler.PROJECT_NAMES);
                return 1;
            }
            Path folder = outputPath.resolve(project).resolve(SAMPLE_FOLDER);
            if (!overwrite && Files.isDirectory(folder)) {
                try (var files = Files.list(folder)) {
                    if (files.findAny().isPresent()) {
                        System.err.println("Error: " + folder + " already contains sample sets, use --overwrite");
                        return 1;
                    }
                }
            }
        }

        long baseSeed = seed != null ? seed : Configurations.newSeed();
        System.out.println("[*] Base seed " + baseSeed);

        for (String project : projects) {
            List<Configuration> allConfigurations =
                    Configurations.all(FeatureModelReader.read(featureIDEPath, project));
            Path folder = outputPath.resolve(project).resolve(SAMPLE_FOLDER);
            Files.createDirectories(folder);

            List<String> seedLines = new ArrayList<>();
            seedLines.add("file\tproject\tsample_size\tsample_id\tseed\tbase_seed\tall_configurations");
            Set<Integer> sampleSizes = new HashSet<>();
            for (int denominator : denominators) {
                int sampleSize = allConfigurations.size() / denominator;
                if (sampleSize == 0) {
                    System.out.println("[!] " + project + ": denominator " + denominator + " gives empty samples, skipped");
                    continue;
                }
                if (!sampleSizes.add(sampleSize)) {
                    // Same size -> same file names and same derived seeds, the samples would be identical
                    System.out.println("[!] " + project + ": denominator " + denominator + " gives sample size "
                            + sampleSize + " again, skipped");
                    continue;
                }
                System.out.println("[*] " + project + ": " + samplesPerSize + " samples with " + sampleSize
                        + " of " + allConfigurations.size() + " configurations");
                for (int sampleId = 0; sampleId < samplesPerSize; sampleId++) {
                    long sampleSeed = Configurations.deriveSeed(baseSeed, project, sampleSize, sampleId);
                    String fileName = "randomSampling-N" + sampleSize + "-" + sampleId + ".txt";
                    Configurations.write(Configurations.randomSample(allConfigurations, sampleSize, sampleSeed),
                            folder.resolve(fileName));
                    seedLines.add(String.join("\t", fileName, project, Integer.toString(sampleSize),
                            Integer.toString(sampleId), Long.toString(sampleSeed), Long.toString(baseSeed),
                            Integer.toString(allConfigurations.size())));
                }
            }
            Path seedFile = outputPath.resolve(project).resolve(SEED_FILE);
            Files.write(seedFile, seedLines, StandardCharsets.UTF_8);
            System.out.println("[*] Seeds written to " + seedFile);
        }
        return 0;
    }
}
