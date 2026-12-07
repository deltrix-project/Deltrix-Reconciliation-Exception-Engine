// Drop into your Spring Boot project (package com.deltrix.imports). Needs the commons-csv dependency:
// org.apache.commons:commons-csv:1.10.0   (not compiled here: fix imports/versions on your machine)
package com.deltrix.imports;

import org.apache.commons.csv.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

@RestController
@RequestMapping("/api/imports")
@CrossOrigin(origins = "http://localhost:5173")
public class ImportController {
    @PostMapping
    public Map<String, Object> upload(@RequestParam("file") MultipartFile file) throws IOException {
        try (var reader = new BufferedReader(new InputStreamReader(file.getInputStream(), StandardCharsets.UTF_8));
             var parser = CSVParser.parse(reader, CSVFormat.DEFAULT.builder().setHeader().setSkipHeaderRecord(true).build())) {
            List<Map<String, String>> rows = new ArrayList<>();
            for (CSVRecord r : parser) rows.add(r.toMap());
            return Map.of("rowCount", rows.size(), "firstRows", rows.stream().limit(5).toList());
        }
    }
}
