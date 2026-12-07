# API contract (agree first, change only by team decision)
CSV columns for both files: id, vendor, invoice, date (YYYY-MM-DD), amount (decimal)
POST /api/imports   multipart file  ->  { rowCount, firstRows }   (grows later: errors, importId)
