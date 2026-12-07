/* FeatureIDE - A Framework for Feature-Oriented Software Development
 * Copyright (C) 2005-2015  FeatureIDE team, University of Magdeburg, Germany
 *
 * This file is part of FeatureIDE.
 *
 * FeatureIDE is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Lesser General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * FeatureIDE is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU Lesser General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public License
 * along with FeatureIDE.  If not, see <http://www.gnu.org/licenses/>.
 *
 * See http://featureide.cs.ovgu.de/ for further information.
 */
package edu.kit.vaft;

import java.io.IOException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;

import de.ovgu.featureide.fm.core.base.IFeatureModel;
import de.ovgu.featureide.fm.core.init.FMCoreLibrary;
import de.ovgu.featureide.fm.core.init.LibraryManager;
import de.ovgu.featureide.fm.core.io.manager.FeatureModelManager;
import de.ovgu.featureide.fm.core.io.manager.FileHandler;

/**
 * Loads a feature model of a FeatureIDE workspace with the FeatureIDE API.
 *
 * @author Joshua Sprey
 * @author Sebastian Krieter
 */
public final class FeatureModelReader {

    static {
        // Necessary call for the FeatureIDE API
        LibraryManager.registerLibrary(FMCoreLibrary.getInstance());
    }

    private FeatureModelReader() {
    }

    /**
     * Loads &lt;workspace&gt;/&lt;projectName&gt;/model.xml (or any model.* file in that folder).
     *
     * @throws IOException if no feature model could be loaded
     */
    public static IFeatureModel read(Path workspace, String projectName) throws IOException {
        Path modelFolder = workspace.resolve(projectName);
        if (!Files.isDirectory(modelFolder)) {
            throw new IOException("Feature model folder not found: " + modelFolder.toAbsolutePath());
        }

        Path modelFile = modelFolder.resolve("model.xml");
        IFeatureModel featureModel = Files.exists(modelFile) ? loadFile(modelFile) : loadAnyModelFile(modelFolder);
        if (featureModel == null) {
            throw new IOException("Could not load a feature model from " + modelFolder.toAbsolutePath());
        }
        return featureModel;
    }

    private static IFeatureModel loadAnyModelFile(Path folder) throws IOException {
        try (DirectoryStream<Path> files = Files.newDirectoryStream(folder,
                file -> Files.isRegularFile(file) && file.getFileName().toString().matches("^model\\.\\w+$"))) {
            for (Path file : files) {
                IFeatureModel featureModel = loadFile(file);
                if (featureModel != null) {
                    return featureModel;
                }
            }
        }
        return null;
    }

    private static IFeatureModel loadFile(Path path) {
        FileHandler<IFeatureModel> fileHandler = FeatureModelManager.getFileHandler(path);
        if (fileHandler.getLastProblems().containsError()) {
            System.err.println("[!] " + path + ": " + fileHandler.getLastProblems().getErrors().get(0).getMessage());
            return null;
        }
        return fileHandler.getObject();
    }
}
