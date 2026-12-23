package com.example.util

import java.util.Calendar
import java.util.TimeZone
import kotlin.math.abs
import kotlin.math.roundToLong

enum class CurrencyUnit {
    TOMAN,
    RIAL
}

object PersianNormalizer {
    private val persianDigits = charArrayOf('۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹')

    fun normalizeQuery(input: String): String {
        return input
            .trim()
            .replace('ي', 'ی')
            .replace('ى', 'ی')
            .replace('ك', 'ک')
            .replace('ة', 'ه')
            .replace('ۀ', 'ه')
            .replace('أ', 'ا')
            .replace('إ', 'ا')
            .replace('آ', 'ا')
            .replace("\u200C", "")
            .replace(" ", "")
            .lowercase()
    }

    fun toPersianDigits(text: String): String {
        val sb = StringBuilder(text.length)
        for (ch in text) {
            when {
                ch in '0'..'9' -> sb.append(persianDigits[ch - '0'])
                ch in '\u0660'..'\u0669' -> sb.append(persianDigits[ch - '\u0660'])
                else -> sb.append(ch)
            }
        }
        return sb.toString()
    }

    fun toEnglishDigits(text: String): String {
        val sb = StringBuilder(text.length)
        for (ch in text) {
            when {
                ch in '۰'..'۹' -> sb.append(('0' + (ch - '۰')))
                ch in '\u0660'..'\u0669' -> sb.append(('0' + (ch - '\u0660')))
                else -> sb.append(ch)
            }
        }
        return sb.toString()
    }
}

object CurrencyFormatter {
    fun formatPrice(rialAmount: Long, unit: CurrencyUnit, showUnit: Boolean = true): String {
        val displayVal = if (unit == CurrencyUnit.TOMAN) rialAmount / 10L else rialAmount
        val formatted = formatWithCommas(displayVal)
        val unitText = if (unit == CurrencyUnit.TOMAN) "تومان" else "ریال"
        return if (showUnit) "${PersianNormalizer.toPersianDigits(formatted)} $unitText"
        else PersianNormalizer.toPersianDigits(formatted)
    }

    fun formatCompactMoney(rialAmount: Long, unit: CurrencyUnit): String {
        val value = if (unit == CurrencyUnit.TOMAN) rialAmount / 10.0 else rialAmount.toDouble()
        val absVal = abs(value)
        val sign = if (value < 0) "−" else ""
        val unitLabel = if (unit == CurrencyUnit.TOMAN) "تومان" else "ریال"
        val formatted = when {
            absVal >= 1_000_000_000.0 -> String.format("%.2f میلیارد", absVal / 1_000_000_000.0)
            absVal >= 1_000_000.0 -> String.format("%.1f میلیون", absVal / 1_000_000.0)
            else -> formatWithCommas(absVal.roundToLong())
        }
        return "${PersianNormalizer.toPersianDigits("$sign$formatted")} $unitLabel"
    }

    fun formatPercent(pct: Double, showPlus: Boolean = true): String {
        val sign = when {
            pct > 0.005 && showPlus -> "+"
            pct < -0.005 -> "−"
            else -> ""
        }
        val num = String.format("%.1f", abs(pct))
        return "${PersianNormalizer.toPersianDigits("$sign$num")}٪"
    }

    /** Honest placeholder when the server has no evaluated number yet. */
    fun formatPercentOrDash(pct: Double?, showPlus: Boolean = true): String =
        if (pct == null) "—" else formatPercent(pct, showPlus)

    fun formatPriceOrDash(rialAmount: Long?, unit: CurrencyUnit, showUnit: Boolean = true): String =
        if (rialAmount == null) "—" else formatPrice(rialAmount, unit, showUnit)

    fun formatInteger(value: Long): String {
        return PersianNormalizer.toPersianDigits(formatWithCommas(value))
    }

    fun formatWithCommas(value: Long): String {
        val negative = value < 0
        val raw = abs(value).toString()
        val sb = StringBuilder()
        val len = raw.length
        for (i in 0 until len) {
            sb.append(raw[i])
            val remaining = len - 1 - i
            if (remaining > 0 && remaining % 3 == 0) {
                sb.append('٬')
            }
        }
        return if (negative) "−$sb" else sb.toString()
    }
}

object JalaliCalendar {
    private val monthNames = arrayOf(
        "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
        "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"
    )

    fun gregorianToJalali(gy: Int, gm: Int, gd: Int): Triple<Int, Int, Int> {
        val gDaysInMonth = intArrayOf(0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
        val gy2 = if (gm > 2) gy + 1 else gy
        var days = 355666 + (365 * gy) + ((gy2 + 3) / 4) - ((gy2 + 99) / 100) +
            ((gy2 + 399) / 400) + gd + gDaysInMonth[gm - 1]
        var jy = -1595 + (33 * (days / 12053))
        days %= 12053
        jy += 4 * (days / 1461)
        days %= 1461
        if (days > 365) {
            jy += (days - 1) / 365
            days = (days - 1) % 365
        }
        val jm: Int
        val jd: Int
        if (days < 186) {
            jm = 1 + (days / 31)
            jd = 1 + (days % 31)
        } else {
            jm = 7 + ((days - 186) / 30)
            jd = 1 + ((days - 186) % 30)
        }
        return Triple(jy, jm, jd)
    }

    fun formatEpochToJalali(epochMillis: Long): String {
        val cal = Calendar.getInstance(TimeZone.getTimeZone("Asia/Tehran")).apply {
            timeInMillis = epochMillis
        }
        val (jy, jm, jd) = gregorianToJalali(
            cal.get(Calendar.YEAR),
            cal.get(Calendar.MONTH) + 1,
            cal.get(Calendar.DAY_OF_MONTH)
        )
        return PersianNormalizer.toPersianDigits("$jd ${monthNames[jm - 1]} $jy")
    }

    fun formatShortJalali(epochMillis: Long): String {
        val cal = Calendar.getInstance(TimeZone.getTimeZone("Asia/Tehran")).apply {
            timeInMillis = epochMillis
        }
        val (jy, jm, jd) = gregorianToJalali(
            cal.get(Calendar.YEAR),
            cal.get(Calendar.MONTH) + 1,
            cal.get(Calendar.DAY_OF_MONTH)
        )
        return PersianNormalizer.toPersianDigits(
            String.format("%04d/%02d/%02d", jy, jm, jd)
        )
    }

    fun todayJalaliLabel(): String = formatEpochToJalali(System.currentTimeMillis())

    /** Formats a YYYYMMDD Jalali integer from the server (e.g. 14051002) as ۱۴۰۵/۱۰/۰۲. */
    fun formatJalaliInt(dateInt: Int?): String {
        if (dateInt == null || dateInt <= 0) return "نامشخص"
        val raw = dateInt.toString()
        return if (raw.length == 8) {
            PersianNormalizer.toPersianDigits("${raw.substring(0, 4)}/${raw.substring(4, 6)}/${raw.substring(6, 8)}")
        } else {
            PersianNormalizer.toPersianDigits(raw)
        }
    }

    fun todayJalaliInt(): Int {
        val cal = Calendar.getInstance(TimeZone.getTimeZone("Asia/Tehran"))
        val (jy, jm, jd) = gregorianToJalali(
            cal.get(Calendar.YEAR),
            cal.get(Calendar.MONTH) + 1,
            cal.get(Calendar.DAY_OF_MONTH)
        )
        return jy * 10000 + jm * 100 + jd
    }

    /** True when the last trading date returned by the server equals today's Tehran Jalali date. */
    fun isSameAsToday(dateInt: Int?): Boolean = dateInt != null && dateInt == todayJalaliInt()

    fun formatEpochToJalaliDateTime(epochMillis: Long): String {
        val cal = Calendar.getInstance(TimeZone.getTimeZone("Asia/Tehran")).apply {
            timeInMillis = epochMillis
        }
        val hh = PersianNormalizer.toPersianDigits(String.format("%02d", cal.get(Calendar.HOUR_OF_DAY)))
        val mm = PersianNormalizer.toPersianDigits(String.format("%02d", cal.get(Calendar.MINUTE)))
        return "${formatEpochToJalali(epochMillis)} • $hh:$mm"
    }
}

/**
 * Deterministic Financial Math & 5 Hard Guardrails (System Design v2.1 Section 1 & 7)
 * Commission reality in Tehran Stock Exchange: ~1.25% round-trip (buy + sell + 0.5% sell tax).
 */
object BourseMath {
    const val ROUND_TRIP_COMMISSION_RATE = 0.0125
    const val BUY_COMMISSION_RATE = 0.003712
    const val SELL_COMMISSION_AND_TAX_RATE = 0.008788
    const val MIN_SAFE_NET_TARGET_PCT = 2.8
    const val SAFE_CONFLUENCE_THRESHOLD = 75

    fun breakEvenPriceRial(avgBuyPriceRial: Long): Long {
        return (avgBuyPriceRial * (1.0 + ROUND_TRIP_COMMISSION_RATE)).roundToLong()
    }

    fun estimatedBuyFeeRial(quantity: Long, buyPriceRial: Long): Long {
        return (quantity * buyPriceRial * BUY_COMMISSION_RATE).roundToLong()
    }

    fun netProfitLossRial(
        quantity: Long,
        avgBuyPriceRial: Long,
        currentPriceRial: Long
    ): Long {
        val grossCost = quantity * avgBuyPriceRial
        val buyFee = (grossCost * BUY_COMMISSION_RATE).roundToLong()
        val grossProceeds = quantity * currentPriceRial
        val sellFeeAndTax = (grossProceeds * SELL_COMMISSION_AND_TAX_RATE).roundToLong()
        return (grossProceeds - sellFeeAndTax) - (grossCost + buyFee)
    }

    fun netProfitLossPct(avgBuyPriceRial: Long, currentPriceRial: Long): Double {
        if (avgBuyPriceRial <= 0L) return 0.0
        val effectiveBuy = avgBuyPriceRial * (1.0 + BUY_COMMISSION_RATE)
        val effectiveSell = currentPriceRial * (1.0 - SELL_COMMISSION_AND_TAX_RATE)
        return ((effectiveSell - effectiveBuy) / effectiveBuy) * 100.0
    }

    fun netExpectedProfitPct(entryRial: Long, targetRial: Long): Double {
        if (entryRial <= 0L) return 0.0
        val grossPct = ((targetRial - entryRial).toDouble() / entryRial.toDouble()) * 100.0
        return grossPct - (ROUND_TRIP_COMMISSION_RATE * 100.0)
    }

    /**
     * Phase 2 fixed weights: Technical 0.30, Fundamental 0.25, Risk/Reward 0.20,
     * Flow 0.15, Macro 0.10. News/rumors have NO score weight (veto/evidence only).
     */
    fun calculateConfluenceScore(
        technical: Int,
        fundamental: Int,
        riskReward: Int,
        orderbookFlow: Int,
        macroCommodity: Int
    ): Int {
        val weighted = 0.30 * technical +
            0.25 * fundamental +
            0.20 * riskReward +
            0.15 * orderbookFlow +
            0.10 * macroCommodity
        return weighted.roundToLong().toInt().coerceIn(0, 100)
    }

    /** Guardrail 3: Lock averaging down when position is in loss AND trend/Codal is negative */
    fun isAveragingDownLocked(
        netPnlPct: Double,
        isDowntrend: Boolean,
        isCodalNegative: Boolean
    ): Boolean {
        return netPnlPct < -1.0 && (isDowntrend || isCodalNegative)
    }
}
