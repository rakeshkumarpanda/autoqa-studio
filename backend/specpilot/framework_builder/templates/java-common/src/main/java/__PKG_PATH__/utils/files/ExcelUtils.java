package __PKG__.utils.files;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.DataFormatter;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;
import org.apache.poi.ss.usermodel.WorkbookFactory;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;

/** Read and write Excel (.xlsx) files. The first row is the header. */
public final class ExcelUtils {

    private ExcelUtils() {
    }

    public static List<Map<String, String>> read(Path file, String sheetName) {
        DataFormatter formatter = new DataFormatter();
        try (InputStream in = Files.newInputStream(file); Workbook book = WorkbookFactory.create(in)) {
            Sheet sheet = sheetName == null ? book.getSheetAt(0) : book.getSheet(sheetName);
            if (sheet == null) {
                throw new IllegalArgumentException("Sheet " + sheetName + " not found in " + file);
            }
            List<Map<String, String>> rows = new ArrayList<>();
            Row headerRow = sheet.getRow(sheet.getFirstRowNum());
            if (headerRow == null) {
                return rows;
            }
            List<String> header = new ArrayList<>();
            for (Cell cell : headerRow) {
                header.add(formatter.formatCellValue(cell).trim());
            }
            for (int r = sheet.getFirstRowNum() + 1; r <= sheet.getLastRowNum(); r++) {
                Row row = sheet.getRow(r);
                if (row == null) {
                    continue;
                }
                Map<String, String> item = new LinkedHashMap<>();
                boolean hasValue = false;
                for (int c = 0; c < header.size(); c++) {
                    String value = formatter.formatCellValue(row.getCell(c));
                    hasValue |= !value.isEmpty();
                    item.put(header.get(c), value);
                }
                if (hasValue) {
                    rows.add(item);
                }
            }
            return rows;
        } catch (IOException e) {
            throw new UncheckedIOException("Could not read " + file, e);
        }
    }

    public static List<Map<String, String>> read(Path file) {
        return read(file, null);
    }

    public static void write(Path file, List<Map<String, Object>> rows, String sheetName) {
        try (Workbook book = new XSSFWorkbook()) {
            Sheet sheet = book.createSheet(sheetName);
            List<String> header = rows.isEmpty() ? List.of() : new ArrayList<>(rows.get(0).keySet());
            Row head = sheet.createRow(0);
            for (int c = 0; c < header.size(); c++) {
                head.createCell(c).setCellValue(header.get(c));
            }
            for (int r = 0; r < rows.size(); r++) {
                Row row = sheet.createRow(r + 1);
                for (int c = 0; c < header.size(); c++) {
                    Object value = rows.get(r).get(header.get(c));
                    if (value instanceof Number number) {
                        row.createCell(c).setCellValue(number.doubleValue());
                    } else {
                        row.createCell(c).setCellValue(value == null ? "" : value.toString());
                    }
                }
            }
            if (file.getParent() != null) {
                Files.createDirectories(file.getParent());
            }
            try (OutputStream out = Files.newOutputStream(file)) {
                book.write(out);
            }
        } catch (IOException e) {
            throw new UncheckedIOException("Could not write " + file, e);
        }
    }
}
