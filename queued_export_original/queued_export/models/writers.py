"""File writers that do not need an HTTP request and keep memory low."""
import csv
import datetime


class CsvWriter:
    mimetype = "text/csv;charset=utf8"

    def __init__(self, env, path, headers, fields):
        self.file = open(path, "w", encoding="utf-8", newline="")
        self.writer = csv.writer(self.file, quoting=csv.QUOTE_ALL)
        self.writer.writerow(headers)
        self.row_count = 0

    def add_row(self, values):
        row = []
        for value in values:
            if value is None or value is False:
                value = ""
            elif isinstance(value, bytes):
                value = value.decode()
            # Protect against formula injection in spreadsheet applications
            if isinstance(value, str) and value.startswith(("=", "-", "+")):
                value = "'" + value
            row.append(value)
        self.writer.writerow(row)
        self.row_count += 1

    def close(self):
        self.file.close()


class XlsxWriter:
    mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    def __init__(self, env, path, headers, fields):
        import xlsxwriter

        self.env = env
        self.fields = fields
        # constant_memory flushes each row to disk as it is written
        self.workbook = xlsxwriter.Workbook(path, {
            "constant_memory": True,
            # text coming from records must never become a formula or a link
            "strings_to_formulas": False,
            "strings_to_urls": False,
        })
        self.sheet = self.workbook.add_worksheet()
        self.row_count = 0

        def style(num_format=None, **extra):
            props = {"text_wrap": True, **extra}
            if num_format:
                props["num_format"] = num_format
            return self.workbook.add_format(props)

        decimals = env["res.currency"].sudo()._read_group([], aggregates=["decimal_places:max"])[0][0]
        self.base_style = style()
        self.date_style = style("yyyy-mm-dd")
        self.datetime_style = style("yyyy-mm-dd hh:mm:ss")
        self.float_style = style("#,##0.00")
        self.monetary_style = style("#,##0." + "0" * (decimals or 2))

        self.sheet.set_column(0, max(0, len(headers) - 1), 30)
        header_style = self.workbook.add_format({"bold": True})
        for column, header in enumerate(headers):
            self.sheet.write_string(0, column, header, header_style)

    def add_row(self, values):
        row = self.row_count + 1
        if row >= self.sheet.xls_rowmax:
            raise ValueError("xlsx_row_limit")
        for column, value in enumerate(values):
            style = self.base_style
            if isinstance(value, bytes):
                value = value.decode(errors="replace")
            elif isinstance(value, (list, tuple, dict)):
                value = str(value)
            if isinstance(value, str):
                value = value.replace("\r", " ")
                if len(value) > self.sheet.xls_strmax:
                    value = self.env._("Content too long for XLSX. Use the CSV format.")
            elif isinstance(value, datetime.datetime):
                style = self.datetime_style
            elif isinstance(value, datetime.date):
                style = self.date_style
            elif isinstance(value, float):
                monetary = self.fields[column].get("type") == "monetary"
                style = self.monetary_style if monetary else self.float_style
            self.sheet.write(row, column, value, style)
        self.row_count += 1

    def close(self):
        self.workbook.close()


WRITERS = {"csv": CsvWriter, "xlsx": XlsxWriter}
