package edu.kit.vaft;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.TreeSet;
import java.util.stream.Collectors;

import de.ovgu.featureide.fm.core.analysis.cnf.CNF;
import de.ovgu.featureide.fm.core.analysis.cnf.LiteralSet;
import de.ovgu.featureide.fm.core.analysis.cnf.formula.FeatureModelFormula;
import de.ovgu.featureide.fm.core.analysis.cnf.generator.configuration.AllConfigurationGenerator;
import de.ovgu.featureide.fm.core.base.IFeatureModel;
import de.ovgu.featureide.fm.core.configuration.Configuration;
import de.ovgu.featureide.fm.core.configuration.Selection;
import de.ovgu.featureide.fm.core.job.LongRunningWrapper;

/**
 * Enumerating, sampling, reading and writing configurations.
 * <p>
 * Configuration file format: one configuration per line, the selected features separated by commas (the format of
 * the sample set files). Empty lines and lines starting with # are ignored. Log files ({@link ResultLog}) can be read
 * as well: the configuration of every UPPAAL project is taken from the features column.
 */
public final class Configurations {

    private Configurations() {
    }

    /** All valid configurations of the feature model, in the (deterministic) order of FeatureIDE. */
    public static List<Configuration> all(IFeatureModel featureModel) {
        FeatureModelFormula formula = new FeatureModelFormula(featureModel);
        CNF cnf = formula.getCNF();
        List<LiteralSet> literalSets = LongRunningWrapper.runMethod(new AllConfigurationGenerator(cnf, Integer.MAX_VALUE));

        List<Configuration> configurations = new ArrayList<>();
        for (LiteralSet literalSet : literalSets) {
            Configuration configuration = new Configuration(formula);
            for (int literal : literalSet.getLiterals()) {
                configuration.setManual(cnf.getVariables().getName(literal),
                        literal > 0 ? Selection.SELECTED : Selection.UNSELECTED);
            }
            configurations.add(configuration);
        }
        return configurations;
    }

    /**
     * Up to sampleCount distinct configurations, uniformly at random. The result only depends on the seed, the
     * sample count and the list of all configurations, so a sample can be recreated from its seed.
     */
    public static List<Configuration> randomSample(List<Configuration> allConfigurations, int sampleCount, long seed) {
        List<Configuration> shuffled = new ArrayList<>(allConfigurations);
        Collections.shuffle(shuffled, new Random(seed));
        return List.copyOf(shuffled.subList(0, Math.min(sampleCount, shuffled.size())));
    }

    /** A new non-negative random seed, for runs where no seed is given. */
    public static long newSeed() {
        return new SecureRandom().nextLong() & Long.MAX_VALUE;
    }

    /**
     * Seed of one sample, derived from the base seed and the sample's identity. Neighbouring samples get unrelated
     * seeds (java.util.Random gives similar first numbers for neighbouring seeds, so base seed + id is not used).
     */
    public static long deriveSeed(long baseSeed, String project, int sampleSize, int sampleId) {
        long seed = mix(baseSeed);
        seed = mix(seed ^ project.hashCode());
        seed = mix(seed ^ sampleSize);
        seed = mix(seed ^ sampleId);
        return seed & Long.MAX_VALUE;
    }

    /** SplitMix64 finalizer. */
    private static long mix(long z) {
        z += 0x9E3779B97F4A7C15L;
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
    }

    /** The line of a configuration in a configuration file. */
    public static String toLine(Configuration configuration) {
        return String.join(",", configuration.getSelectedFeatureNames());
    }

    public static void write(List<Configuration> configurations, Path file) throws IOException {
        write(configurations, file, "");
    }

    /** Writes the configurations after the header (e.g. "# key=value" lines, which {@link #read} ignores). */
    public static void write(List<Configuration> configurations, Path file, String header) throws IOException {
        Path parent = file.toAbsolutePath().getParent();
        Files.createDirectories(parent);
        Files.writeString(file, header + configurations.stream().map(c -> toLine(c) + "\n").collect(Collectors.joining()),
                StandardCharsets.UTF_8);
    }

    /**
     * Reads a configuration file. Every configuration is looked up in allConfigurations, so only valid
     * configurations are accepted and the result is identical to freshly sampled configurations.
     *
     * @throws IOException if a line is not a valid configuration of the feature model
     */
    public static List<Configuration> read(Path file, List<Configuration> allConfigurations) throws IOException {
        Map<Set<String>, Configuration> bySelectedFeatures = new HashMap<>();
        for (Configuration configuration : allConfigurations) {
            bySelectedFeatures.put(new TreeSet<>(configuration.getSelectedFeatureNames()), configuration);
        }

        List<Configuration> configurations = new ArrayList<>();
        List<String> lines = Files.readAllLines(file, StandardCharsets.UTF_8);
        int featuresColumn = -1;       // >= 0 once the column names of a log file have been read
        String previousUppaalProject = null;
        for (int i = 0; i < lines.size(); i++) {
            String line = lines.get(i).strip();
            String features;
            if (line.isEmpty() || line.startsWith("#")) {
                continue;
            } else if (line.startsWith(ResultLog.COLUMNS.get(0) + "\t")) {
                featuresColumn = List.of(line.split("\t")).indexOf("features");
                continue;
            } else if (featuresColumn >= 0) {
                // Log file: several rows (queries) per UPPAAL project, the configuration is taken once
                String[] cells = lines.get(i).split("\t", -1);
                if (cells[0].equals(previousUppaalProject)) {
                    continue;
                }
                previousUppaalProject = cells[0];
                features = cells[featuresColumn];
            } else {
                features = line;
            }
            Set<String> selected = new TreeSet<>(List.of(features.split(",")));
            selected.removeIf(String::isBlank);
            Configuration configuration = bySelectedFeatures.get(selected);
            if (configuration == null) {
                throw new IOException(file + " line " + (i + 1) + " is not a valid configuration of the feature model: "
                        + selected);
            }
            configurations.add(configuration);
        }
        if (configurations.isEmpty()) {
            throw new IOException("No configurations in " + file);
        }
        return configurations;
    }

    /**
     * Finds the configurations of UPPAAL projects by the configuration comment of {@link UPPAALReader}.
     *
     * @return comment -> configuration; null values mark comments that match several configurations
     */
    public static Map<Set<String>, Configuration> byConfigurationComment(List<Configuration> allConfigurations) {
        Map<Set<String>, Configuration> byComment = new HashMap<>();
        for (Configuration configuration : allConfigurations) {
            Set<String> key = commentKey(configuration.toString().replace('\n', ','));
            if (byComment.containsKey(key)) {
                byComment.put(key, null); // ambiguous
            } else {
                byComment.put(key, configuration);
            }
        }
        return byComment;
    }

    public static Set<String> commentKey(String comment) {
        Set<String> key = new TreeSet<>(List.of(comment.split(",")));
        key.removeIf(String::isBlank);
        return key;
    }
}
