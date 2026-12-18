package __PKG__.utils.files;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Path;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;

/** Read text from PDF files, for example a downloaded invoice. */
public final class PdfUtils {

    private PdfUtils() {
    }

    public static String readText(Path file) {
        try (PDDocument document = Loader.loadPDF(file.toFile())) {
            return new PDFTextStripper().getText(document);
        } catch (IOException e) {
            throw new UncheckedIOException("Could not read " + file, e);
        }
    }

    public static int pageCount(Path file) {
        try (PDDocument document = Loader.loadPDF(file.toFile())) {
            return document.getNumberOfPages();
        } catch (IOException e) {
            throw new UncheckedIOException("Could not read " + file, e);
        }
    }

    public static boolean contains(Path file, String expected) {
        return readText(file).replaceAll("\\s+", " ").contains(expected.replaceAll("\\s+", " "));
    }
}
