package __PKG__.utils.files;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import java.util.stream.Stream;

/** Folder and file system helpers: create, clean, list, wait for a download. */
public final class FolderUtils {

    private FolderUtils() {
    }

    public static Path ensureFolder(Path folder) {
        try {
            return Files.createDirectories(folder);
        } catch (IOException e) {
            throw new UncheckedIOException("Could not create " + folder, e);
        }
    }

    public static void cleanFolder(Path folder) {
        if (Files.exists(folder)) {
            try (Stream<Path> walk = Files.walk(folder)) {
                walk.sorted(Comparator.reverseOrder()).forEach(path -> path.toFile().delete());
            } catch (IOException e) {
                throw new UncheckedIOException("Could not clean " + folder, e);
            }
        }
        ensureFolder(folder);
    }

    public static List<Path> listFiles(Path folder, String extension) {
        if (!Files.isDirectory(folder)) {
            return List.of();
        }
        try (Stream<Path> files = Files.list(folder)) {
            return files.filter(Files::isRegularFile)
                    .filter(p -> extension == null || p.getFileName().toString().toLowerCase().endsWith(extension.toLowerCase()))
                    .sorted().toList();
        } catch (IOException e) {
            throw new UncheckedIOException("Could not list " + folder, e);
        }
    }

    public static Optional<Path> newestFile(Path folder) {
        return listFiles(folder, null).stream().max(Comparator.comparingLong(p -> p.toFile().lastModified()));
    }

    /** Waits until a file appears and stops growing, for example a browser download. */
    public static Path waitForFile(Path file, Duration timeout) {
        Instant end = Instant.now().plus(timeout);
        long lastSize = -1;
        while (Instant.now().isBefore(end)) {
            if (Files.isRegularFile(file)) {
                long size = file.toFile().length();
                if (size > 0 && size == lastSize) {
                    return file;
                }
                lastSize = size;
            }
            try {
                Thread.sleep(250); // polling a file, not waiting on the app
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        throw new IllegalStateException("File " + file + " did not appear within " + timeout.toSeconds() + " seconds");
    }
}
