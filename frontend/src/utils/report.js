import { zipSync, strToU8 as encode } from 'fflate'
import { downloadBlob } from './download.js'

const strToU8 = (value) => new Uint8Array(encode(value))

// Inline text cells keep identifiers, dates and user input literal.
export function workbook(rows) {
  const safeFormula = (value) => {
    const text = String(value ?? '').replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, '')
    if (!text) return ''
    const trimmed = text.replace(/^[ \t\r\n]+/, '')
    if (/^[=+\-@\t\r\n]/.test(text) || /^[=+\-@]/.test(trimmed)) {
      return "'" + text
    }
    return text
  }
  const esc = (s) =>
    safeFormula(s)
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
  const ns = 'http://schemas.openxmlformats.org/'
  const rel = ns + 'officeDocument/2006/relationships'
  const sheet = ns + 'spreadsheetml/2006/main'
  function links(type, target) {
    return strToU8(
      '<Relationships xmlns="' +
        ns +
        'package/2006/relationships"><Relationship Id="rId1" Type="' +
        rel +
        '/' +
        type +
        '" Target="' +
        target +
        '"/></Relationships>',
    )
  }
  return zipSync({
    '[Content_Types].xml': strToU8(
      '<Types xmlns="' +
        ns +
        'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
    ),
    '_rels/.rels': links('officeDocument', 'xl/workbook.xml'),
    'xl/workbook.xml': strToU8(
      '<workbook xmlns="' +
        sheet +
        '" xmlns:r="' +
        rel +
        '"><sheets><sheet name="UTH" sheetId="1" r:id="rId1"/></sheets></workbook>',
    ),
    'xl/_rels/workbook.xml.rels': links('worksheet', 'worksheets/sheet1.xml'),
    'xl/worksheets/sheet1.xml': strToU8(
      '<worksheet xmlns="' +
        sheet +
        '"><sheetData>' +
        rows
          .map(
            (row) =>
              '<row>' +
              row
                .map(
                  (v) =>
                    '<c t="inlineStr"><is><t xml:space="preserve">' +
                    esc(Array.isArray(v) ? v.join('; ') : v) +
                    '</t></is></c>',
                )
                .join('') +
              '</row>',
          )
          .join('') +
        '</sheetData></worksheet>',
    ),
  })
}

export function report(rows, name) {
  downloadBlob(
    new Blob([workbook(rows)], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
    name + '.xlsx',
  )
}

export function invalidRows(items) {
  const bad = items.filter((item) => !item.valid)
  const keys = Array.from(new Set(bad.flatMap((item) => Object.keys(item.data))))
  return [
    [...keys, 'Lỗi cần sửa', 'Vị trí gốc'],
    ...bad.map((item) => [
      ...keys.map((k) => item.data[k]),
      item.errors.join('; '),
      item.source_file + ' · ' + item.origin,
    ]),
  ]
}
