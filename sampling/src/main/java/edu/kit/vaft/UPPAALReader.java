package edu.kit.vaft;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;

import de.ovgu.featureide.fm.core.configuration.Configuration;
import de.ovgu.featureide.fm.core.configuration.SelectableFeature;
import de.ovgu.featureide.fm.core.configuration.Selection;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.nodes.TextNode;
import org.jsoup.parser.Parser;
import org.jsoup.parser.Tag;

/**
 * Reads a VAFT (UPPAAL project), writes the feature activations of one configuration and the queries into it,
 * and saves the result as a new UPPAAL project.
 * <p>
 * The system declaration of the VAFT has to contain two marked blocks:
 * <pre>
 * FM_ID_MAPPING                               one line per feature: featureName:uppaalName:uppaalId
 * ...
 * FM_ID_MAPPING
 * /**AUTO_GENERATED_FEATURE_ACTIVATIONS**&#47;  replaced by uppaalName = FM_activate(uppaalId); / FM_deactivate(...)
 * ...
 * /**AUTO_GENERATED_FEATURE_ACTIVATIONS**&#47;
 * </pre>
 */
public class UPPAALReader {

    private static final String FM_ID_MAPPING = "FM_ID_MAPPING";
    private static final String FEATURE_ACTIVATIONS = "/**AUTO_GENERATED_FEATURE_ACTIVATIONS**/";

    private final Document uppaalProject;

    public UPPAALReader(File file) throws IOException {
        uppaalProject = Jsoup.parse(file, "UTF-8", "", Parser.xmlParser());
        uppaalProject.outputSettings()
                .syntax(Document.OutputSettings.Syntax.xml)
                .prettyPrint(false);
    }

    private TextNode getSystemNode() {
        return uppaalProject.select("nta system").first().textNodes().getFirst();
    }

    /** Replaces the feature activation block of the system declaration with the given configuration. */
    public void setupFeatures(Configuration configuration) {
        TextNode systemTextNode = getSystemNode();
        String systemCode = systemTextNode.getWholeText();

        // featureName:uppaalName:uppaalId, one per line
        String fmMappingCode = between(systemCode, FM_ID_MAPPING).replaceAll("(?m)^[ \\t]*\\r?\\n", "");
        List<String[]> fmMappings = Arrays.stream(fmMappingCode.split("\n")).map(entry -> entry.split(":")).toList();

        String activationCode = between(systemCode, FEATURE_ACTIVATIONS);

        StringBuilder newActivationCode = new StringBuilder();
        newActivationCode.append("//").append(configuration.toString().replace('\n', ',')).append('\n');
        for (String[] fmMapping : fmMappings) {
            for (SelectableFeature feature : configuration.getFeatures()) {
                if (fmMapping[0].equals(feature.getName().replace(' ', '_'))) {
                    String method = feature.getSelection() == Selection.SELECTED ? "FM_activate" : "FM_deactivate";
                    newActivationCode.append(fmMapping[1]).append(" = ").append(method)
                            .append("(").append(fmMapping[2]).append(");\n");
                    break;
                }
            }
        }

        systemTextNode.text(systemCode.replace(activationCode, newActivationCode.toString()));
    }

    /**
     * The configuration comment that {@link #setupFeatures} writes as first line of the feature activation block
     * (the selected features of Configuration.toString(), separated by commas), or null if there is none.
     */
    public String getConfigurationComment() {
        String firstLine = between(getSystemNode().getWholeText(), FEATURE_ACTIVATIONS).strip().split("\n", 2)[0].strip();
        return firstLine.startsWith("//") ? firstLine.substring(2) : null;
    }

    /** Text between the first and the last occurrence of the marker (without the line break after the first one). */
    private static String between(String code, String marker) {
        return code.substring(code.indexOf(marker) + marker.length() + 1, code.lastIndexOf(marker));
    }

    /** Replaces all queries of the project. */
    public void setQueries(List<String> queries) {
        Element queriesElement = uppaalProject.select("nta queries").getFirst();
        queriesElement.getElementsByTag("query").remove();

        for (String queryText : queries) {
            Element queryElement = new Element(Tag.valueOf("query"), "");
            Element formulaElement = new Element(Tag.valueOf("formula"), "");
            Element commentElement = new Element(Tag.valueOf("comment"), "");
            formulaElement.text(queryText);
            commentElement.text("Automatically generated query");
            queryElement.appendChild(formulaElement);
            queryElement.appendChild(commentElement);
            queriesElement.appendChild(queryElement);
        }
    }

    public void saveProjectTo(Path folder, String fileName) throws IOException {
        Files.writeString(folder.resolve(fileName), uppaalProject.children().first().outerHtml(), StandardCharsets.UTF_8);
    }
}
