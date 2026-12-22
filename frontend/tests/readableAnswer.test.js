import { describe, expect, it } from 'vitest'
import { readableAnswer } from '../src/utils/readableAnswer.js'

const steps = [
  'Mang thẻ bạn đọc và xuất trình khi làm thủ tục mượn.',
  'Tìm sách bằng máy tính hoặc trong kho.',
  'Dùng sơ đồ kho và bảng chỉ dẫn kệ để tìm đúng cuốn, rồi mang sách đến quầy thủ thư để ghi mượn.',
  'Kiểm tra tình trạng tài liệu trước khi nhận; không tự mang tài liệu ra ngoài khi chưa làm thủ tục.',
]

describe('readableAnswer', () => {
  it('puts each instruction on its own line without changing a word', () => {
    const shown = readableAnswer(steps.join(' '))
    expect(shown.split('\n')).toEqual(steps.map(step => `- ${step}`))
  })

  it('keeps links after the paragraph and leaves structured or short answers alone', () => {
    const link = 'Truy cập trực tiếp: [OPAC Thư viện UTH](https://opacthuvien.ut.edu.vn/opac/)'
    expect(readableAnswer(`${steps.join(' ')}\n\n${link}`).endsWith(`\n\n${link}`)).toBe(true)
    for (const text of ['Thư viện nghỉ Chủ nhật. Bạn đến vào thứ Hai nhé.', `**Có.**\n\n1. ${steps[0]}\n2. ${steps[1]}`, '', null]) {
      expect(readableAnswer(text)).toBe(text || '')
    }
  })

  it('does not cut phone numbers, addresses or academic titles', () => {
    const text = 'Bạn gọi (028) 35.126.169 hoặc đến B301A trong giờ phục vụ để được hướng dẫn cụ thể từng bước. '
      + 'TS. Nguyễn Văn An phụ trách lớp kỹ năng thông tin cho sinh viên năm nhất và học viên cao học của trường. '
      + 'Mở https://thuvienso.ut.edu.vn/home rồi chọn bộ sưu tập phù hợp với môn học của bạn.'
    expect(readableAnswer(text).split('\n')).toHaveLength(3)
  })
})
