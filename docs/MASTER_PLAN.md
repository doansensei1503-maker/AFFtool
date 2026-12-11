# MASTER PLAN

**Project:** AFFILIATE INTELLIGENCE & PROFIT SYSTEM · **Brand:** Món Đáng Mua
**Repo:** https://github.com/doansensei1503-maker/AFFtool
**Status:** MVP core implemented and tested (v0.1.0)

## Mục tiêu
1. Nghiệp vụ Affiliate trước: tìm sản phẩm đáng bán, hiểu khách hàng, tối ưu chuyển đổi.
2. Thương mại hóa phần mềm sau khi kiểm chứng giá trị thực tế (license/subscription).

## Nguyên tắc
- Local-first, nhẹ (8 GB RAM), không phụ thuộc dịch vụ trả phí để chạy.
- Không bịa dữ liệu: mọi con số phải có nguồn hoặc được đánh dấu giả định.
- Tuân thủ điều khoản TikTok Shop / Shopee; không scraping trái phép, không tài khoản giả.
- Không credential trong code, log, extension hay repo public.

## Lộ trình phase
| Phase | Nội dung | Trạng thái |
|---|---|---|
| 0 | Project Audit | ✅ hoàn thành |
| 1 | API Feasibility | 🟡 một phần (chờ key GenzShop mới; TikTok/Shopee ngoài phạm vi hiện tại) |
| 2 | Market Research (P0 theo Directive 004) | ⬜ NOT STARTED |
| 3 | Product Design (PRD, kiến trúc, schema, scoring) | ✅ hoàn thành |
| 4 | Build MVP | ✅ hoàn thành (mock AI; live AI chờ key) |
| 5 | Chrome Extension | ✅ code xong, chưa test tay trong Chrome |
| 6 | Commercial Hardening | ⬜ NOT STARTED |
| 7 | QA | 🟡 unit/API test đạt 29/29; E2E/extension test thủ công chưa làm |

## Directive 004 – phạm vi chốt
- AI duy nhất: GenzShop Gemini Gateway. Không tích hợp Muse / TikTok Shop / Shopee API ở phạm vi này.
- Thứ tự: Phase A (audit, P0 fixes) → B (Gemini provider + API settings) → C (market research)
  → D (Market/Product/Consumer Intelligence) → E (Content/Audience/Muse Prompt Studio)
  → F (Chrome Extension) → G (Profit Analytics + Decision Engine) → H (QA + packaging).
- Phase A và B (phần mock) đã hoàn thành.
