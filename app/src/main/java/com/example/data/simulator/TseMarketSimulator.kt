package com.example.data.simulator

import com.example.data.local.PortfolioLotEntity
import com.example.data.model.BuyerActionCode
import com.example.data.model.BuyerCard
import com.example.data.model.CandlePoint
import com.example.data.model.CodalEvidence
import com.example.data.model.CodalReportRow
import com.example.data.model.EvidenceBundle
import com.example.data.model.HolderActionCode
import com.example.data.model.HolderCard
import com.example.data.model.HotPickCard
import com.example.data.model.HotPicksResult
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.ImpactDirection
import com.example.data.model.InstrumentInfo
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.LedgerRecord
import com.example.data.model.MarketRegime
import com.example.data.model.MarketType
import com.example.data.model.Metrics3D
import com.example.data.model.NewsRumorItem
import com.example.data.model.NewsSourceTier
import com.example.data.model.ProviderHealthItem
import com.example.data.model.ProviderStatus
import com.example.data.model.RiskLevel
import com.example.data.model.SafetyBadge
import com.example.data.model.ScanStageId
import com.example.data.model.SymbolAnalysisResult
import com.example.data.model.SystemHealthSnapshot
import com.example.data.model.TrafficLight
import com.example.util.BourseMath
import com.example.util.PersianNormalizer
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToLong

/**
 * Deterministic Tehran Stock Exchange (TSE) Simulator & Parallel Analysis Engine.
 * Covers all 12 core TSE symbols, 35-candle OHLCV history, Codal/News evidence,
 * 5 Hard Guardrails, and realistic 10-second SSE live streaming with Persian AI thoughts.
 */
object TseMarketSimulator {

    val instruments: List<InstrumentInfo> by lazy { buildInstruments() }

    fun findByInsCode(insCode: String): InstrumentInfo? =
        instruments.firstOrNull { it.insCode == insCode }

    fun search(rawQuery: String): List<InstrumentInfo> {
        val q = PersianNormalizer.normalizeQuery(rawQuery)
        if (q.isBlank()) return instruments
        return instruments.filter { inst ->
            PersianNormalizer.normalizeQuery(inst.ticker).contains(q) ||
                PersianNormalizer.normalizeQuery(inst.companyName).contains(q) ||
                PersianNormalizer.normalizeQuery(inst.sectorName).contains(q) ||
                PersianNormalizer.normalizeQuery(inst.marketType.labelFa).contains(q)
        }
    }

    fun defaultFatherLots(): List<PortfolioLotEntity> {
        val now = System.currentTimeMillis()
        val dayMs = 86_400_000L
        return listOf(
            // فولاد: سود مطمئن و روند سالم -> نگهداری میان‌مدت
            PortfolioLotEntity(
                insCode = "46348559193224090",
                ticker = "فولاد",
                companyName = "فولاد مبارکه اصفهان",
                quantity = 25_000,
                buyPriceRial = 4_950,
                feePaidRial = BourseMath.estimatedBuyFeeRial(25_000, 4_950),
                buyDateEpoch = now - (12 * dayMs),
                notes = "پله اصلی سرمایه‌گذاری"
            ),
            // فملی: نزدیک مقاومت مهم با سود مناسب -> فروش پله‌ای / نگهداری با حد ضرر متحرک
            PortfolioLotEntity(
                insCode = "35425587644337450",
                ticker = "فملی",
                companyName = "ملی صنایع مس ایران",
                quantity = 18_000,
                buyPriceRial = 7_620,
                feePaidRial = BourseMath.estimatedBuyFeeRial(18_000, 7_620),
                buyDateEpoch = now - (4 * dayMs),
                notes = "پله اول پس از گزارش کدال"
            ),
            // خساپا: در ضرر و روند نزولی -> فعال شدن قفل سخت منع میانگین‌کم‌کردن!
            PortfolioLotEntity(
                insCode = "44891482026867833",
                ticker = "خساپا",
                companyName = "سایپا",
                quantity = 40_000,
                buyPriceRial = 2_480,
                feePaidRial = BourseMath.estimatedBuyFeeRial(40_000, 2_480),
                buyDateEpoch = now - (2 * dayMs),
                notes = "خرید قبلی بدون حد ضرر"
            )
        )
    }

    fun analyzeSymbol(
        instrument: InstrumentInfo,
        ownedLots: List<PortfolioLotEntity>
    ): SymbolAnalysisResult {
        val confluence = BourseMath.calculateConfluenceScore(
            technical = instrument.techScore,
            fundamentalCodal = instrument.fundScore,
            verifiedNews = instrument.newsScore,
            macroCommodity = instrument.macroScore,
            orderbookFlow = instrument.flowScore,
            riskReward = instrument.rrScore
        )

        val riskLevel = when {
            instrument.isHalted || instrument.isSellQueueLocked || instrument.isDowntrend || confluence < 60 -> RiskLevel.HIGH
            confluence >= 80 && !instrument.isCodalNegative -> RiskLevel.LOW
            else -> RiskLevel.MEDIUM
        }

        val metrics3D = Metrics3D(
            dataQualityPct = instrument.dataQualityPct,
            confluenceScore = confluence,
            riskLevel = riskLevel
        )

        // Buyer Card with Hard Guardrails
        val grossUpsidePct = ((instrument.resistanceRial - instrument.currentPriceRial).toDouble() /
            instrument.currentPriceRial.toDouble()) * 100.0
        val netUpsidePct = BourseMath.netExpectedProfitPct(
            instrument.currentPriceRial,
            instrument.resistanceRial
        )

        var guardrailNote: String? = null
        val buyerAction = when {
            instrument.isHalted || instrument.isSellQueueLocked -> {
                guardrailNote = "قانون ایمنی نقدشوندگی: به دلیل قفل صف فروش یا ریسک توقف، ورود مسدود است."
                BuyerActionCode.AVOID
            }
            instrument.isDowntrend && instrument.isCodalNegative -> {
                guardrailNote = "قانون ضدضرر: روند نزولی همزمان با گزارش کدال منفی است؛ ورود ممنوع."
                BuyerActionCode.AVOID
            }
            grossUpsidePct < BourseMath.MIN_SAFE_NET_TARGET_PCT -> {
                guardrailNote = "قانون کارمزد و سربه‌سر: فاصله تا مقاومت کمتر از ۲.۸٪ است؛ پس از کسر ۱.۲۵٪ کارمزد توجیه ندارد."
                BuyerActionCode.WAIT
            }
            confluence >= 84 && instrument.volumeRatioToMonthly >= 1.8 && !instrument.isBuyQueueLocked ->
                BuyerActionCode.BUY_NOW
            confluence >= 76 -> BuyerActionCode.SCALE_IN
            confluence >= 68 -> BuyerActionCode.BUY_PULLBACK
            else -> {
                guardrailNote = "امتیاز هم‌گرایی زیر حد نصاب امن ۷۵ است؛ صبر تا تایید شواهد توصیه می‌شود."
                BuyerActionCode.WAIT
            }
        }

        val entryLow = (instrument.currentPriceRial * 0.985).roundToLong()
        val entryHigh = (instrument.currentPriceRial * 1.008).roundToLong()
        val buyerRationale = when (buyerAction) {
            BuyerActionCode.BUY_NOW -> "هم‌راستایی کامل شکست مقاومت، ورود پول حقیقی و رشد فروش ماهانه کدال با نسبت ریسک به ریوارد جذاب."
            BuyerActionCode.SCALE_IN -> "روند میان‌مدت صعودی و بنیادی قوی است؛ ورود در دو پله ریسک نوسان روزانه را کنترل می‌کند."
            BuyerActionCode.BUY_PULLBACK -> "سهم بنیادی قابل قبول دارد اما قیمت کمی از حمایت فاصله گرفته؛ روی اصلاح تا محدوده خرید کمین کنید."
            BuyerActionCode.WAIT -> "در قیمت فعلی حاشیه سود خالص پس از کارمزد ۱.۲۵٪ کافی نیست یا شواهد هنوز هم‌گرا نشده‌اند."
            BuyerActionCode.AVOID -> "ریسک افت بیشتر یا عدم نقدشوندگی بالاست؛ حفظ اصل سرمایه اولویت مطلق دارد."
        }

        val buyerCard = BuyerCard(
            actionCode = buyerAction,
            entryLowRial = entryLow,
            entryHighRial = entryHigh,
            step1Pct = if (buyerAction == BuyerActionCode.BUY_NOW) 60 else 40,
            step2Pct = if (buyerAction == BuyerActionCode.BUY_NOW) 40 else 60,
            stopLossRial = instrument.atrStopLossRial,
            targetRial = instrument.resistanceRial,
            netExpectedProfitPct = netUpsidePct,
            rationaleFa = buyerRationale,
            guardrailNoteFa = guardrailNote,
            evidence = instrument.evidence
        )

        // Holder Card (using father's real lots if owned, otherwise hypothetical reference at current price)
        val totalQty = ownedLots.sumOf { it.quantity }
        val isOwned = totalQty > 0L
        val avgBuy = if (isOwned) {
            val totalCost = ownedLots.sumOf { it.quantity * it.buyPriceRial }
            totalCost / totalQty
        } else {
            instrument.currentPriceRial
        }
        val breakEven = BourseMath.breakEvenPriceRial(avgBuy)
        val netPnlRial = if (isOwned) {
            BourseMath.netProfitLossRial(totalQty, avgBuy, instrument.currentPriceRial)
        } else 0L
        val netPnlPct = if (isOwned) {
            BourseMath.netProfitLossPct(avgBuy, instrument.currentPriceRial)
        } else 0.0

        val avgDownLocked = BourseMath.isAveragingDownLocked(
            netPnlPct = netPnlPct,
            isDowntrend = instrument.isDowntrend,
            isCodalNegative = instrument.isCodalNegative
        )

        val holderAction = when {
            instrument.currentPriceRial <= instrument.atrStopLossRial ||
                (instrument.isDowntrend && instrument.isCodalNegative) -> HolderActionCode.EXIT_FAST
            netPnlPct >= 10.0 && grossUpsidePct < 4.5 -> HolderActionCode.PARTIAL_SELL
            confluence >= 82 && !instrument.isDowntrend && netPnlPct >= 2.0 -> HolderActionCode.HOLD_MEDIUM
            confluence >= 75 && !instrument.isDowntrend -> HolderActionCode.HOLD_SHORT
            avgDownLocked -> HolderActionCode.EXIT_FAST
            else -> HolderActionCode.PARTIAL_SELL
        }

        val trailingStop = max(
            instrument.atrStopLossRial,
            if (netPnlPct > 6.0) breakEven else instrument.atrStopLossRial
        )

        val avgDownWarning = if (avgDownLocked) {
            "⛔ قفل ضدضرر فعال: به دلیل روند نزولی یا گزارش ضعیف کدال، «میانگین کم کردن» در ضرر اکیداً ممنوع و در سیستم قفل شده است. فقط در پولبک به فکر سبک‌سازی یا خروج باشید."
        } else null

        val holderRationale = when (holderAction) {
            HolderActionCode.HOLD_MEDIUM -> "روند صعودی و بنیادی کدال حامی سهم است؛ با رعایت حد ضرر متحرک برای هدف میان‌مدت نگهداری کنید."
            HolderActionCode.HOLD_SHORT -> "جریان پول مثبت است؛ تا زمانی که حمایت کلیدی حفظ شود، سهم را نگه دارید."
            HolderActionCode.SCALE_IN_SAFE -> "پوزیشن در سود و روند تاییدشده است؛ افزودن پله‌ای با رعایت حد ضرر مجاز است."
            HolderActionCode.PARTIAL_SELL -> "قیمت به مقاومت نزدیک شده است؛ ذخیره بخشی از سود (۳۰ تا ۵۰٪) از برگشت سود جلوگیری می‌کند."
            HolderActionCode.EXIT_FAST -> "ساختار تکنیکال و جریان نقدینگی تضعیف شده؛ برای جلوگیری از تعمیق ضرر، خروج منضبط اولویت دارد."
        }

        val holderCard = HolderCard(
            isOwned = isOwned,
            quantity = totalQty,
            avgBuyPriceRial = avgBuy,
            breakEvenPriceRial = breakEven,
            netPnlRial = netPnlRial,
            netPnlPct = netPnlPct,
            actionCode = holderAction,
            trailingStopRial = trailingStop,
            averagingDownLocked = avgDownLocked,
            averagingDownWarningFa = avgDownWarning,
            rationaleFa = holderRationale,
            evidence = instrument.evidence
        )

        return SymbolAnalysisResult(
            instrument = instrument,
            metrics3D = metrics3D,
            buyerCard = buyerCard,
            holderCard = holderCard
        )
    }

    fun evaluateTrafficLight(action: HolderActionCode, avgDownLocked: Boolean): TrafficLight {
        if (avgDownLocked) return TrafficLight.RED
        return when (action) {
            HolderActionCode.HOLD_MEDIUM, HolderActionCode.HOLD_SHORT, HolderActionCode.SCALE_IN_SAFE -> TrafficLight.GREEN
            HolderActionCode.PARTIAL_SELL -> TrafficLight.AMBER
            HolderActionCode.EXIT_FAST -> TrafficLight.RED
        }
    }

    /**
     * Generates a realistic ~9.5-second SSE stream for Live Hot Picks
     * emitting all 6 stages, smooth incremental Persian AI reasoning, and 12 ranked cards (4 per horizon).
     */
    fun streamLiveHotPicks(): Flow<HotPicksSseEvent> = flow {
        emit(
            HotPicksSseEvent.StageUpdate(
                percent = 15,
                stepId = ScanStageId.MARKET_FILTER,
                messageFa = "در حال فیلتر لحظه‌ای ۸۱۲ نماد بورس و فرابورس و انتخاب ۱۸ کاندیدای برتر...",
                etaSeconds = 9
            )
        )
        streamThoughtChunks(
            "غربالگری تابلوی TSETMC انجام شد: از ۸۱۲ نماد فعال، نمادهای متوقف و قفل در صف فروش حذف شدند. ۱۸ کاندیدا با حجم مشکوک و قدرت خریدار بالای ۱.۷ برای ۳ افق تفکیک شدند.\n"
        ) { emit(it) }

        emit(
            HotPicksSseEvent.StageUpdate(
                percent = 40,
                stepId = ScanStageId.CHARTS_TA,
                messageFa = "در حال دریافت کندل‌های ۲ دقیقه‌ای و روزانه تعدیل‌شده و محاسبه RSI، ایچیموکو و ATR...",
                etaSeconds = 7
            )
        )
        streamThoughtChunks(
            "تحلیل تکنیکال موازی: شکست مقاومت ۲۰ روزه در «فولاد» و «اهرم» تایید شد. واگرایی مثبت RSI در «شپنا» و «وبملت» دیده می‌شود؛ حد ضرر ATR برای هر ۱۸ سهم محاسبه شد.\n"
        ) { emit(it) }

        emit(
            HotPicksSseEvent.StageUpdate(
                percent = 65,
                stepId = ScanStageId.CODAL_SCAN,
                messageFa = "در حال دریافت و تطبیق آخرین گزارش‌های فروش ماهانه و افشای کدال برای ۱۸ سهم منتخب...",
                etaSeconds = 5
            )
        )
        streamThoughtChunks(
            "بررسی کدال: فروش ماهانه آذر «فملی» رشد ۳۸٪ و «فخوز» رشد ۲۹٪ ثبت کرده است. P/E «فولاد» زیر میانگین صنعت است. گزارش «خساپا» همچنان حاشیه سود عملیاتی منفی نشان می‌دهد (حذف از فهرست خرید).\n"
        ) { emit(it) }

        emit(
            HotPicksSseEvent.StageUpdate(
                percent = 80,
                stepId = ScanStageId.WEB_NEWS,
                messageFa = "در حال خزش رسانه‌های بورس، خوشه‌بندی اخبار و راستی‌آزمایی شایعات در برابر کدال...",
                etaSeconds = 3
            )
        )
        streamThoughtChunks(
            "راستی‌آزمایی اخبار: ۱۲ بازنشر شایعه افزایش سرمایه «خودرو» در کانال‌ها به ۱ منبع تاییدنشده تقلیل یافت و وزن خرید به آن داده نشد. خبر رسمی تسعیر نرخ خوراک «شپنا» و «فارس» تایید کدال دارد.\n"
        ) { emit(it) }

        emit(
            HotPicksSseEvent.StageUpdate(
                percent = 95,
                stepId = ScanStageId.AI_THINKING,
                messageFa = "در حال جمع‌بندی هم‌گرایی ۶ لایه و اعمال ۵ قانون سخت ضدضرر و کارمزد ۱.۲۵٪...",
                etaSeconds = 1
            )
        )
        streamThoughtChunks(
            "اعمال ۵ قانون ضدضرر: کارمزد ۱.۲۵٪ رفت‌وبرگشت از تمام اهداف کسر شد. برای رتبه‌هایی که امتیاز زیر ۷۵ دارند، نشان هشدار «بهترینِ موجود — احتیاط زیر حد نصاب» درج گردید. ۱۲ پیشنهاد نهایی آماده است."
        ) { emit(it) }

        emit(
            HotPicksSseEvent.StageUpdate(
                percent = 100,
                stepId = ScanStageId.RISK_GUARD,
                messageFa = "اسکن زنده بازار با موفقیت تکمیل شد.",
                etaSeconds = 0
            )
        )
        delay(280)
        emit(HotPicksSseEvent.FinalResult(buildHotPicksResult()))
    }

    private suspend fun streamThoughtChunks(
        sentence: String,
        emitter: suspend (HotPicksSseEvent.AiThoughtDelta) -> Unit
    ) {
        val words = sentence.split(" ")
        val chunkSize = 4
        var idx = 0
        while (idx < words.size) {
            val end = min(idx + chunkSize, words.size)
            val chunk = words.subList(idx, end).joinToString(" ") +
                if (end < words.size) " " else ""
            emitter(HotPicksSseEvent.AiThoughtDelta(chunk))
            delay(170)
            idx = end
        }
    }

    fun buildHotPicksResult(): HotPicksResult {
        val byTicker = instruments.associateBy { it.ticker }

        fun makeCard(
            rank: Int,
            ticker: String,
            scoreOverride: Int,
            targetMultiplier: Double,
            actionLabel: String,
            reason: String
        ): HotPickCard {
            val inst = byTicker.getValue(ticker)
            val targetRial = (inst.currentPriceRial * targetMultiplier).roundToLong()
            val netProfit = BourseMath.netExpectedProfitPct(inst.currentPriceRial, targetRial)
            val badge = if (scoreOverride >= BourseMath.SAFE_CONFLUENCE_THRESHOLD) {
                SafetyBadge.STRONG_CONVERGENCE
            } else {
                SafetyBadge.CAUTION_BEST_AVAILABLE
            }
            return HotPickCard(
                rank = rank,
                insCode = inst.insCode,
                ticker = inst.ticker,
                companyName = inst.companyName,
                currentPriceRial = inst.currentPriceRial,
                confluenceScore = scoreOverride,
                safetyBadge = badge,
                entryLowRial = (inst.currentPriceRial * 0.99).roundToLong(),
                entryHighRial = (inst.currentPriceRial * 1.006).roundToLong(),
                targetRial = targetRial,
                netExpectedProfitPct = netProfit,
                stopLossRial = inst.atrStopLossRial,
                actionLabelFa = actionLabel,
                shortReasonFa = reason,
                evidence = inst.evidence
            )
        }

        val intraday = listOf(
            makeCard(
                1, "اهرم", 86, 1.046, "نوسان کنترل‌شده (پله‌ای)",
                "حجم ۲.۶ برابری، قدرت خریدار ۲.۳ و حباب NAV منفی ۱.۴٪ بدون قفل صف خرید."
            ),
            makeCard(
                2, "شپنا", 81, 1.043, "ورود سریع با حد ضرر کوتاه",
                "کندل ۲ دقیقه‌ای صعودی بالای VWAP همراه با ورود ۲۴ میلیارد تومان پول حقیقی."
            ),
            makeCard(
                3, "وبملت", 77, 1.041, "خرید روی پولبک لحظه‌ای",
                "شکست مقاومت روزانه با افزایش سرانه خریدار به ۶۸ میلیون تومان."
            ),
            makeCard(
                4, "وتجارت", 71, 1.040, "فقط زیر نظر — احتیاط",
                "مومنتوم لحظه‌ای مثبت اما زیر حد نصاب ۷۵؛ فقط با حجم کوچک و حد ضرر دقیق."
            )
        )

        val shortTerm = listOf(
            makeCard(
                1, "شپنا", 87, 1.125, "خرید پله‌ای (۳ تا ۱۰ روز)",
                "تراز ۵ روزه ورود پول مثبت + واگرایی مثبت RSI و حمایت کرک‌اسپرد پالایشی."
            ),
            makeCard(
                2, "فخوز", 83, 1.112, "خرید پله‌ای",
                "خروج از فشردگی قیمتی با رشد ۲۹٪ فروش ماهانه در آخرین گزارش کدال."
            ),
            makeCard(
                3, "وبملت", 79, 1.098, "کمین در اصلاح",
                "تسعیر دارایی ارزی و حفظ حمایت EMA20 با نسبت ریسک به ریوارد ۲.۸."
            ),
            makeCard(
                4, "ذوب", 72, 1.088, "احتیاط — زیر حد نصاب امن",
                "واکنش مثبت به کف کانال اما گزارش کدال خنثی؛ تنها در صورت تثبیت حجم وارد شوید."
            )
        )

        val mediumTerm = listOf(
            makeCard(
                1, "فولاد", 89, 1.245, "خرید پله‌ای میان‌مدت",
                "بالای EMA50 و ابر ایچیموکو، P/E کمتر از صنعت و جهش صادراتی در کدال."
            ),
            makeCard(
                2, "فملی", 86, 1.225, "نگهداری / ورود در اصلاح",
                "هم‌راستایی رشد مس جهانی با رشد ۳۸٪ درآمد ماهانه کدال و ورود پیوسته پول هوشمند."
            ),
            makeCard(
                3, "فارس", 80, 1.205, "خرید پله‌ای دو مرحله‌ای",
                "واکنش قوی به حمایت هفتگی و چشم‌انداز سود تقسیمی پایدار هلدینگ."
            ),
            makeCard(
                4, "شستا", 73, 1.195, "احتیاط — پله سبک",
                "ارزندگی نسبت به NAV اما شتاب ورود پول هنوز به حد نصاب ۷۵ نرسیده است."
            )
        )

        return HotPicksResult(
            generatedAtEpoch = System.currentTimeMillis(),
            marketRegime = MarketRegime(
                state = "CAUTIOUS_SIDEWAYS",
                titleFa = "رژیم بازار: خنثی متمایل به احتیاط",
                summaryFa = "روند شاخص کل در محدوده مقاومتی متعادل است؛ ورود فقط به‌صورت پله‌ای، با کسر ۱.۲۵٪ کارمزد و رعایت دقیق حد ضرر ATR توصیه می‌شود.",
                isNegative = false
            ),
            intradayHours = intraday,
            shortTermDays = shortTerm,
            mediumTerm45d = mediumTerm
        )
    }

    fun getLedgerPerformance(): LedgerPerformanceSummary {
        val records = listOf(
            LedgerRecord(
                id = "rec-101",
                sourceLabelFa = "پیشنهاد میان‌مدت",
                ticker = "فولاد",
                actionLabelFa = "خرید پله‌ای",
                confluenceScore = 88,
                dateJalali = "۱۴۰۵/۰۸/۱۲",
                eval5dPct = 4.6,
                eval20dPct = 14.8,
                eval60dPct = 23.4,
                benchmark20dPct = 5.2
            ),
            LedgerRecord(
                id = "rec-102",
                sourceLabelFa = "پیشنهاد کوتاه‌مدت",
                ticker = "فملی",
                actionLabelFa = "ورود سریع",
                confluenceScore = 85,
                dateJalali = "۱۴۰۵/۰۸/۲۰",
                eval5dPct = 5.2,
                eval20dPct = 12.1,
                eval60dPct = 19.8,
                benchmark20dPct = 4.8
            ),
            LedgerRecord(
                id = "rec-103",
                sourceLabelFa = "پیشنهاد کوتاه‌مدت",
                ticker = "شپنا",
                actionLabelFa = "خرید پله‌ای",
                confluenceScore = 82,
                dateJalali = "۱۴۰۵/۰۸/۲۷",
                eval5dPct = 3.8,
                eval20dPct = 10.4,
                eval60dPct = 16.5,
                benchmark20dPct = 4.1
            ),
            LedgerRecord(
                id = "rec-104",
                sourceLabelFa = "نوسان چند ساعته",
                ticker = "اهرم",
                actionLabelFa = "نوسان کنترل‌شده",
                confluenceScore = 84,
                dateJalali = "۱۴۰۵/۰۹/۰۳",
                eval5dPct = 6.1,
                eval20dPct = 9.5,
                eval60dPct = 14.2,
                benchmark20dPct = 3.9
            ),
            LedgerRecord(
                id = "rec-105",
                sourceLabelFa = "هشدار ضدضرر",
                ticker = "ذوب",
                actionLabelFa = "احتیاط / حد ضرر",
                confluenceScore = 71,
                dateJalali = "۱۴۰۵/۰۹/۰۸",
                eval5dPct = -1.9,
                eval20dPct = -2.4,
                eval60dPct = 1.2,
                benchmark20dPct = 3.5
            ),
            LedgerRecord(
                id = "rec-106",
                sourceLabelFa = "پیشنهاد میان‌مدت",
                ticker = "فخوز",
                actionLabelFa = "خرید پله‌ای",
                confluenceScore = 83,
                dateJalali = "۱۴۰۵/۰۹/۱۲",
                eval5dPct = 4.1,
                eval20dPct = 11.7,
                eval60dPct = 18.0,
                benchmark20dPct = 4.0
            )
        )
        val avg5 = records.map { it.eval5dPct }.average()
        val avg20 = records.map { it.eval20dPct }.average()
        val avg60 = records.map { it.eval60dPct }.average()
        val bench20 = records.map { it.benchmark20dPct }.average()
        val winRate = (records.count { it.eval20dPct > 0 }.toDouble() / records.size) * 100.0

        return LedgerPerformanceSummary(
            winRatePct = winRate,
            avg5dReturnPct = avg5,
            avg20dReturnPct = avg20,
            avg60dReturnPct = avg60,
            tedpix20dBenchmarkPct = bench20,
            alphaVsIndexPct = avg20 - bench20,
            records = records
        )
    }

    fun getSimulatedSystemHealth(serverUrl: String, isLiveMode: Boolean): SystemHealthSnapshot {
        return SystemHealthSnapshot(
            checkedAtEpoch = System.currentTimeMillis(),
            isLiveMode = isLiveMode,
            serverUrl = serverUrl,
            diskFreeGb = 1.82,
            overallMessageFa = if (isLiveMode) {
                "عدم دریافت پاسخ از سرور؛ نمایش آخرین وضعیت شبیه‌ساز آفلاین."
            } else {
                "موتور قطعی ضدضرر و شبیه‌ساز بازار بورس ایران آماده و پایدار است."
            },
            providers = listOf(
                ProviderHealthItem(
                    id = "tsetmc",
                    nameFa = "تابلوی بورس (TSETMC)",
                    roleFa = "عمق ۵ سطحه، حقیقی/حقوقی، تاریخچه تعدیل‌شده",
                    status = ProviderStatus.CONNECTED,
                    latencyMs = 142,
                    quotaInfoFa = "کش ۳ دقیقه‌ای فعال"
                ),
                ProviderHealthItem(
                    id = "brsapi",
                    nameFa = "داده لحظه‌ای (BrsApi.ir)",
                    roleFa = "کندل ۲ دقیقه‌ای، دلار و طلای داخلی",
                    status = ProviderStatus.CONNECTED,
                    latencyMs = 198,
                    quotaInfoFa = "۱۸۴ از ۱۰۰۰ درخواست روزانه"
                ),
                ProviderHealthItem(
                    id = "codal",
                    nameFa = "سامانه کدال (Codal.ir)",
                    roleFa = "گزارش فروش ماهانه و افشای اطلاعات",
                    status = ProviderStatus.CONNECTED,
                    latencyMs = 410,
                    quotaInfoFa = "وقفه ۲.۵ ثانیه‌ای ضدبلاک فعال"
                ),
                ProviderHealthItem(
                    id = "news_search",
                    nameFa = "خزشگر اخبار و شایعات",
                    roleFa = "RSS بورس + خوشه‌بندی ضدتکرار",
                    status = ProviderStatus.DELAYED,
                    latencyMs = 680,
                    quotaInfoFa = "فیلتر شایعه ۱۰ به ۱ فعال"
                ),
                ProviderHealthItem(
                    id = "ai_engine",
                    nameFa = "هسته استدلال AI (Dual-Path)",
                    roleFa = "پالایش خبر + استریم تفکر + پشتیبان قطعی",
                    status = ProviderStatus.CONNECTED,
                    latencyMs = 320,
                    quotaInfoFa = "کش تحلیل ۴ ساعته"
                )
            )
        )
    }

    private fun generateCandles(
        basePrice: Long,
        trendUp: Boolean,
        seed: Int
    ): List<CandlePoint> {
        val list = mutableListOf<CandlePoint>()
        var current = (basePrice * if (trendUp) 0.87 else 1.11).toDouble()
        val count = 32
        val target = basePrice.toDouble()
        for (i in 0 until count) {
            val progress = i.toDouble() / (count - 1).toDouble()
            val wave = kotlin.math.sin((i + seed) * 0.65) * (basePrice * 0.016)
            val drift = (target - current) / max(1, count - i)
            val open = current
            val close = if (i == count - 1) target else max(basePrice * 0.72, open + drift + wave)
            val spread = abs(close - open) + basePrice * (0.008 + ((i * 7 + seed) % 5) * 0.002)
            val high = max(open, close) + spread * 0.55
            val low = min(open, close) - spread * 0.45
            val vol = 18.0 + ((i * 13 + seed * 5) % 42) + if (i > count - 5 && trendUp) 22.0 else 0.0
            list.add(
                CandlePoint(
                    label = "${i + 1}",
                    open = open.roundToLong(),
                    high = high.roundToLong(),
                    low = low.roundToLong(),
                    close = close.roundToLong(),
                    volumeMillion = vol
                )
            )
            current = close
        }
        return list
    }

    private fun buildInstruments(): List<InstrumentInfo> {
        return listOf(
            InstrumentInfo(
                insCode = "46348559193224090",
                ticker = "فولاد",
                companyName = "فولاد مبارکه اصفهان",
                marketType = MarketType.BOURSE,
                sectorName = "فلزات اساسی",
                currentPriceRial = 5_480,
                dailyChangePct = 2.6,
                volumeRatioToMonthly = 2.3,
                buyerPowerRatio = 2.4,
                realMoneyFlowBillionToman = 34.5,
                pe = 6.1,
                sectorPe = 7.4,
                rsi14 = 59.0,
                supportRial = 5_180,
                resistanceRial = 6_820,
                atrStopLossRial = 5_090,
                techScore = 88,
                fundScore = 92,
                newsScore = 82,
                macroScore = 86,
                flowScore = 90,
                rrScore = 91,
                candles = generateCandles(5_480, true, 1),
                codalReports = listOf(
                    CodalReportRow("گزارش فعالیت ماهانه دوره ۱ ماهه", "آذر ۱۴۰۵", 34.2, "۱۴۰۵/۰۹/۰۵", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Foolad09"),
                    CodalReportRow("صورت مالی میان‌دوره‌ای ۶ ماهه", "شهریور ۱۴۰۵", 26.8, "۱۴۰۵/۰۷/۲۸", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Foolad06")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "فولاد",
                    technicalSummary = "تثبیت بالای میانگین ۵۰ روزه و شکست مقاومت ۲۰ روزه با حجم ۲.۳ برابر میانگین ماهانه؛ RSI روی ۵۹ بدون اشباع خرید.",
                    orderbookFlowSummary = "ورود ۳۴.۵ میلیارد تومان پول حقیقی در ۳ روز اخیر؛ سرانه خرید ۲.۴ برابر فروش بدون قفل صف.",
                    fundamentalCodal = CodalEvidence(
                        summary = "رشد ۳۴٪ مبلغ فروش ماهانه آذر در گزارش کدال؛ P/E سهم ۶.۱ در برابر میانگین صنعت ۷.۴.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Foolad09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("ثبت رکورد فروش ورق گرم در گزارش ماهانه کدال", NewsSourceTier.OFFICIAL_CODAL, ImpactDirection.POSITIVE, "https://codal.ir"),
                        NewsRumorItem("افزایش تقاضای صادراتی شمش فولاد منطقه", NewsSourceTier.CREDIBLE_MEDIA, ImpactDirection.POSITIVE, "https://donya-e-eqtesad.com", 3)
                    ),
                    invalidationAndRisk = "در صورت شکست حمایت ۵٬۰۹۰ ریال (۵۰۹ تومان) با حجم بالا یا خروج پول حقیقی بیش از ۲۰ میلیارد تومان، سناریوی صعودی باطل می‌شود."
                )
            ),
            InstrumentInfo(
                insCode = "35425587644337450",
                ticker = "فملی",
                companyName = "ملی صنایع مس ایران",
                marketType = MarketType.BOURSE,
                sectorName = "فلزات اساسی",
                currentPriceRial = 8_640,
                dailyChangePct = 2.1,
                volumeRatioToMonthly = 1.9,
                buyerPowerRatio = 2.1,
                realMoneyFlowBillionToman = 29.0,
                pe = 6.8,
                sectorPe = 7.4,
                rsi14 = 63.0,
                supportRial = 8_120,
                resistanceRial = 10_580,
                atrStopLossRial = 7_980,
                techScore = 84,
                fundScore = 90,
                newsScore = 80,
                macroScore = 92,
                flowScore = 84,
                rrScore = 85,
                candles = generateCandles(8_640, true, 2),
                codalReports = listOf(
                    CodalReportRow("گزارش فعالیت ماهانه آذر", "آذر ۱۴۰۵", 38.4, "۱۴۰۵/۰۹/۰۴", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Femeli09"),
                    CodalReportRow("افشای اطلاعات با اهمیت گروه الف", "آبان ۱۴۰۵", 31.0, "۱۴۰۵/۰۸/۱۸", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Femeli08")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "فملی",
                    technicalSummary = "کانال صعودی منظم بالای ابر ایچیموکو؛ واکنش مثبت به حمایت ۸٬۱۲۰ ریال و نزدیک شدن به مقاومت اول.",
                    orderbookFlowSummary = "ورود ۲۹ میلیارد تومان پول حقیقی؛ قدرت خریدار ۲.۱ و عمق خرید منسجم در ۵ سطر اول.",
                    fundamentalCodal = CodalEvidence(
                        summary = "جهش ۳۸٪ درآمد ماهانه کدال هم‌راستا با رشد قیمت جهانی مس؛ حاشیه سود عملیاتی پایدار ۵۴٪.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Femeli09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("گزارش رشد فروش کاتد مس در سامانه کدال منتشر شد", NewsSourceTier.OFFICIAL_CODAL, ImpactDirection.POSITIVE, "https://codal.ir"),
                        NewsRumorItem("عبور مس جهانی از مقاومت ۹٬۴۰۰ دلاری", NewsSourceTier.CREDIBLE_MEDIA, ImpactDirection.POSITIVE, "https://tgju.org", 4)
                    ),
                    invalidationAndRisk = "از دست رفتن سطح ۷٬۹۸۰ ریال یا ریزش بیش از ۴٪ قیمت مس جهانی سناریو را باطل می‌کند."
                )
            ),
            InstrumentInfo(
                insCode = "7745894403636165",
                ticker = "شپنا",
                companyName = "پالایش نفت اصفهان",
                marketType = MarketType.BOURSE,
                sectorName = "فرآورده‌های نفتی",
                currentPriceRial = 7_150,
                dailyChangePct = 2.9,
                volumeRatioToMonthly = 2.5,
                buyerPowerRatio = 2.6,
                realMoneyFlowBillionToman = 24.2,
                pe = 5.7,
                sectorPe = 6.9,
                rsi14 = 56.0,
                supportRial = 6_780,
                resistanceRial = 8_050,
                atrStopLossRial = 6_690,
                techScore = 88,
                fundScore = 86,
                newsScore = 84,
                macroScore = 82,
                flowScore = 91,
                rrScore = 89,
                candles = generateCandles(7_150, true, 3),
                codalReports = listOf(
                    CodalReportRow("اطلاعیه شفاف‌سازی نرخ تسعیر خوراک", "آذر ۱۴۰۵", 27.5, "۱۴۰۵/۰۹/۰۶", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Shapna09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "شپنا",
                    technicalSummary = "واگرایی مثبت RSI در تایم روزانه و شکست خط روند نزولی کوتاه‌مدت با حجم ۲.۵ برابر میانگین.",
                    orderbookFlowSummary = "ورود ۲۴.۲ میلیارد تومان پول حقیقی؛ قدرت خریدار ۲.۶ و نبود قفل صف خرید.",
                    fundamentalCodal = CodalEvidence(
                        summary = "اطلاعیه شفاف‌سازی کدال بهبود نرخ تسعیر و کرک‌اسپرد را تایید کرده؛ P/E زیر میانگین پالایشی‌ها.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Shapna09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("تایید نرخ جدید تسعیر خوراک شرکت در اطلاعیه شفاف‌سازی", NewsSourceTier.OFFICIAL_CODAL, ImpactDirection.POSITIVE, "https://codal.ir"),
                        NewsRumorItem("شنیده‌های افزایش سرمایه ۱۰۰ درصدی از سود انباشته", NewsSourceTier.UNVERIFIED_RUMOR, ImpactDirection.POSITIVE, "https://t.me", 10)
                    ),
                    invalidationAndRisk = "شکست حمایت ۶٬۶۹۰ ریال یا ابلاغیه منفی در فرمول نرخ خوراک پالایشی‌ها سناریو را باطل می‌کند."
                )
            ),
            InstrumentInfo(
                insCode = "17914401175772326",
                ticker = "اهرم",
                companyName = "صندوق سهامی اهرمی کاریزما",
                marketType = MarketType.ETF,
                sectorName = "صندوق اهرمی",
                currentPriceRial = 22_850,
                dailyChangePct = 3.4,
                volumeRatioToMonthly = 2.6,
                buyerPowerRatio = 2.3,
                realMoneyFlowBillionToman = 41.0,
                pe = 0.0,
                sectorPe = 0.0,
                rsi14 = 61.0,
                supportRial = 21_700,
                resistanceRial = 24_100,
                atrStopLossRial = 21_550,
                techScore = 89,
                fundScore = 82,
                newsScore = 76,
                macroScore = 84,
                flowScore = 93,
                rrScore = 86,
                candles = generateCandles(22_850, true, 4),
                codalReports = listOf(
                    CodalReportRow("گزارش خالص ارزش دارایی‌ها (NAV)", "آذر ۱۴۰۵", 18.2, "۱۴۰۵/۰۹/۰۷", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Ahrom09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "اهرم",
                    technicalSummary = "مومنتوم قوی کندل‌های ۲ دقیقه‌ای بالای میانگین متحرک وزنی؛ شکست سقف ۵ روزه با حجم سنگین.",
                    orderbookFlowSummary = "ورود ۴۱ میلیارد تومان پول حقیقی؛ نقدشوندگی بسیار بالا و امکان خروج سریع بدون صف.",
                    fundamentalCodal = CodalEvidence(
                        summary = "معامله با حباب منفی ۱.۴٪ نسبت به NAV ابطالی (FIPIRAN)؛ ترکیب پرتفوی متمرکز بر نمادهای دلاری.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Ahrom09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("به‌روزرسانی ترکیب دارایی‌های صندوق در گزارش ماهانه", NewsSourceTier.OFFICIAL_CODAL, ImpactDirection.POSITIVE, "https://codal.ir")
                    ),
                    invalidationAndRisk = "به دلیل ماهیت اهرمی، در صورت چرخش منفی شاخص کل یا شکست ۲۱٬۵۵۰ ریال خروج فوری الزامی است."
                )
            ),
            InstrumentInfo(
                insCode = "778253364357513",
                ticker = "وبملت",
                companyName = "بانک ملت",
                marketType = MarketType.BOURSE,
                sectorName = "بانک‌ها و موسسات اعتباری",
                currentPriceRial = 3_920,
                dailyChangePct = 1.9,
                volumeRatioToMonthly = 2.0,
                buyerPowerRatio = 1.95,
                realMoneyFlowBillionToman = 19.5,
                pe = 4.3,
                sectorPe = 5.8,
                rsi14 = 55.0,
                supportRial = 3_720,
                resistanceRial = 4_340,
                atrStopLossRial = 3_680,
                techScore = 80,
                fundScore = 83,
                newsScore = 74,
                macroScore = 78,
                flowScore = 81,
                rrScore = 80,
                candles = generateCandles(3_920, true, 5),
                codalReports = listOf(
                    CodalReportRow("ترازنامه درآمد تسهیلات آذر", "آذر ۱۴۰۵", 24.1, "۱۴۰۵/۰۹/۰۵", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Vbmellat09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "وبملت",
                    technicalSummary = "حفظ حمایت EMA20 و تشکیل کف بالاتر؛ RSI روی ۵۵ و فضای مناسب تا مقاومت ۴٬۳۴۰ ریال.",
                    orderbookFlowSummary = "ورود ۱۹.۵ میلیارد تومان پول حقیقی و سرانه خریدار ۶۸ میلیون تومان.",
                    fundamentalCodal = CodalEvidence(
                        summary = "رشد ۲۴٪ درآمد تسهیلات و کارمزد در گزارش ماهانه کدال؛ کمترین P/E در گروه بانکی (۴.۳).",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Vbmellat09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("انتشار گزارش رشد تراز عملیاتی ماهانه بانک در کدال", NewsSourceTier.OFFICIAL_CODAL, ImpactDirection.POSITIVE, "https://codal.ir")
                    ),
                    invalidationAndRisk = "شکست حمایت ۳٬۶۸۰ ریال یا محدودیت جدید نرخ سود بین‌بانکی سناریو را تضعیف می‌کند."
                )
            ),
            InstrumentInfo(
                insCode = "38562023309929172",
                ticker = "فخوز",
                companyName = "فولاد خوزستان",
                marketType = MarketType.BOURSE,
                sectorName = "فلزات اساسی",
                currentPriceRial = 4_260,
                dailyChangePct = 2.2,
                volumeRatioToMonthly = 2.1,
                buyerPowerRatio = 2.05,
                realMoneyFlowBillionToman = 14.8,
                pe = 6.3,
                sectorPe = 7.4,
                rsi14 = 58.0,
                supportRial = 4_020,
                resistanceRial = 4_790,
                atrStopLossRial = 3_960,
                techScore = 83,
                fundScore = 85,
                newsScore = 78,
                macroScore = 84,
                flowScore = 82,
                rrScore = 84,
                candles = generateCandles(4_260, true, 6),
                codalReports = listOf(
                    CodalReportRow("گزارش تولید و فروش آذر ماه", "آذر ۱۴۰۵", 29.0, "۱۴۰۵/۰۹/۰۵", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Fakhoz09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "فخوز",
                    technicalSummary = "خروج از الگوی فشردگی مثلثی با افزایش حجم ۲.۱ برابری و تثبیت بالای میانگین ۲۰ روزه.",
                    orderbookFlowSummary = "ورود ۱۴.۸ میلیارد تومان پول حقیقی طی ۵ روز کاری متوالی.",
                    fundamentalCodal = CodalEvidence(
                        summary = "رشد ۲۹٪ فروش ماهانه در کدال با تمرکز بر صادرات تختال و بلوم؛ نسبت P/E جذاب ۶.۳.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Fakhoz09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("بهبود تامین برق خطوط تولید فولاد جنوب در پاییز", NewsSourceTier.CREDIBLE_MEDIA, ImpactDirection.POSITIVE, "https://farsnews.ir", 2)
                    ),
                    invalidationAndRisk = "در صورت افت زیر ۳٬۹۶۰ ریال یا محدودیت ناگهانی گاز صنایع در زمستان، حد ضرر فعال شود."
                )
            ),
            InstrumentInfo(
                insCode = "44891482026867833",
                ticker = "خساپا",
                companyName = "سایپا",
                marketType = MarketType.BOURSE,
                sectorName = "خودرو و ساخت قطعات",
                currentPriceRial = 2_120,
                dailyChangePct = -2.4,
                volumeRatioToMonthly = 0.85,
                buyerPowerRatio = 0.62,
                realMoneyFlowBillionToman = -22.5,
                pe = -4.2,
                sectorPe = 8.5,
                rsi14 = 33.0,
                supportRial = 2_010,
                resistanceRial = 2_240,
                atrStopLossRial = 2_060,
                isDowntrend = true,
                isCodalNegative = true,
                techScore = 34,
                fundScore = 28,
                newsScore = 40,
                macroScore = 45,
                flowScore = 30,
                rrScore = 32,
                candles = generateCandles(2_120, false, 7),
                codalReports = listOf(
                    CodalReportRow("صورت مالی میان‌دوره‌ای ۶ ماهه (زیان‌ده)", "شهریور ۱۴۰۵", -14.5, "۱۴۰۵/۰۷/۳۰", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Khesapa06")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "خساپا",
                    technicalSummary = "روند نزولی واضح زیر تمام میانگین‌های متحرک؛ شکست پی‌درپی حمایت‌ها و ضعف مومنتوم خریدار.",
                    orderbookFlowSummary = "خروج ۲۲.۵ میلیارد تومان پول حقیقی؛ سرانه فروش نزدیک به دو برابر خرید.",
                    fundamentalCodal = CodalEvidence(
                        summary = "زیان عملیاتی انباشته و افت ۱۴.۵٪ حاشیه فروش در آخرین گزارش کدال؛ نرخ‌گذاری دستوری ریسک اصلی است.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Khesapa06"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("شایعه تجدید ارزیابی فوری زمین‌های کارخانه در شبکه‌های اجتماعی", NewsSourceTier.CONTRADICTED, ImpactDirection.NEUTRAL, "https://codal.ir", 14),
                        NewsRumorItem("تکذیب برنامه تجدید ارزیابی در اطلاعیه شفاف‌سازی کدال", NewsSourceTier.OFFICIAL_CODAL, ImpactDirection.NEGATIVE, "https://codal.ir")
                    ),
                    invalidationAndRisk = "هشدار جدی: هرگونه میانگین‌کم‌کردن در این روند نزولی قفل است. تنها تثبیت بالای ۲٬۳۵۰ ریال همراه با تغییر بنیادی وضعیت را عوض می‌کند."
                )
            ),
            InstrumentInfo(
                insCode = "65883838195688438",
                ticker = "خودرو",
                companyName = "ایران خودرو",
                marketType = MarketType.BOURSE,
                sectorName = "خودرو و ساخت قطعات",
                currentPriceRial = 2_890,
                dailyChangePct = -0.9,
                volumeRatioToMonthly = 1.1,
                buyerPowerRatio = 0.88,
                realMoneyFlowBillionToman = -9.4,
                pe = -6.1,
                sectorPe = 8.5,
                rsi14 = 42.0,
                supportRial = 2_760,
                resistanceRial = 3_040,
                atrStopLossRial = 2_710,
                isDowntrend = true,
                isCodalNegative = false,
                techScore = 48,
                fundScore = 42,
                newsScore = 50,
                macroScore = 52,
                flowScore = 46,
                rrScore = 49,
                candles = generateCandles(2_890, false, 8),
                codalReports = listOf(
                    CodalReportRow("گزارش فروش ماهانه آذر", "آذر ۱۴۰۵", 4.1, "۱۴۰۵/۰۹/۰۵", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Khodro09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "خودرو",
                    technicalSummary = "نوسان فرسایشی زیر مقاومت ۳٬۰۴۰ ریال؛ هنوز تایید تغییر روند صادر نشده است.",
                    orderbookFlowSummary = "خروج ۹.۴ میلیارد تومان پول حقیقی؛ توازن شکننده در تابلوی معاملات.",
                    fundamentalCodal = CodalEvidence(
                        summary = "رشد اسمی ۴٪ فروش ماهانه بدون پوشش کامل هزینه مالی؛ زیان انباشته همچنان بالاست.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Khodro09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("شایعه واگذاری بلوک مدیریتی در کانال‌های تلگرامی (۱۲ بازنشر)", NewsSourceTier.UNVERIFIED_RUMOR, ImpactDirection.POSITIVE, "https://t.me", 12)
                    ),
                    invalidationAndRisk = "خرید بر اساس شایعه تاییدنشده ممنوع است؛ شکست ۲٬۷۱۰ ریال ریسک افت تا ۲٬۴۵۰ ریال دارد."
                )
            ),
            InstrumentInfo(
                insCode = "63917421733088077",
                ticker = "وتجارت",
                companyName = "بانک تجارت",
                marketType = MarketType.BOURSE,
                sectorName = "بانک‌ها و موسسات اعتباری",
                currentPriceRial = 2_610,
                dailyChangePct = 1.6,
                volumeRatioToMonthly = 1.75,
                buyerPowerRatio = 1.72,
                realMoneyFlowBillionToman = 11.2,
                pe = 5.4,
                sectorPe = 5.8,
                rsi14 = 53.0,
                supportRial = 2_490,
                resistanceRial = 2_760,
                atrStopLossRial = 2_460,
                techScore = 73,
                fundScore = 71,
                newsScore = 66,
                macroScore = 72,
                flowScore = 74,
                rrScore = 70,
                candles = generateCandles(2_610, true, 9),
                codalReports = listOf(
                    CodalReportRow("گزارش عملکرد ماهانه آذر", "آذر ۱۴۰۵", 15.2, "۱۴۰۵/۰۹/۰۵", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Tejarat09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "وتجارت",
                    technicalSummary = "تحرک مثبت کوتاه‌مدت در کف کانال؛ مقاومت ۲٬۷۶۰ ریال نزدیک است و نیاز به حجم بیشتر دارد.",
                    orderbookFlowSummary = "ورود ۱۱.۲ میلیارد تومان پول حقیقی؛ قدرت خریدار ۱.۷۲.",
                    fundamentalCodal = CodalEvidence(
                        summary = "رشد ۱۵٪ درآمد کارمزد در گزارش ماهانه کدال؛ در محدوده میانگین صنعت بانکی.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Tejarat09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("ارائه برنامه بهبود کفایت سرمایه در مجمع فوق‌العاده", NewsSourceTier.CREDIBLE_MEDIA, ImpactDirection.POSITIVE, "https://bource24.ir", 2)
                    ),
                    invalidationAndRisk = "امتیاز زیر ۷۵ است؛ در صورت ناتوانی در عبور از ۲٬۷۶۰ ریال یا افت زیر ۲٬۴۶۰ ریال از معامله خارج شوید."
                )
            ),
            InstrumentInfo(
                insCode = "9211775239375291",
                ticker = "ذوب",
                companyName = "ذوب آهن اصفهان",
                marketType = MarketType.FARABOURSE,
                sectorName = "فلزات اساسی",
                currentPriceRial = 2_440,
                dailyChangePct = 1.3,
                volumeRatioToMonthly = 1.6,
                buyerPowerRatio = 1.55,
                realMoneyFlowBillionToman = 7.4,
                pe = 9.2,
                sectorPe = 7.4,
                rsi14 = 49.0,
                supportRial = 2_310,
                resistanceRial = 2_690,
                atrStopLossRial = 2_280,
                techScore = 74,
                fundScore = 66,
                newsScore = 72,
                macroScore = 75,
                flowScore = 73,
                rrScore = 74,
                candles = generateCandles(2_440, true, 10),
                codalReports = listOf(
                    CodalReportRow("گزارش فروش ماهانه آذر (فرابورس)", "آذر ۱۴۰۵", 11.4, "۱۴۰۵/۰۹/۰۵", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Zob09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "ذوب",
                    technicalSummary = "برگشت آرام از حمایت ۲٬۳۱۰ ریال با تشکیل الگوی کف دوقلو؛ نیازمند تایید شکست ۲٬۵۲۰ ریال.",
                    orderbookFlowSummary = "ورود ملایم ۷.۴ میلیارد تومان پول حقیقی؛ فشار فروش حقوقی کاهش یافته است.",
                    fundamentalCodal = CodalEvidence(
                        summary = "رشد ۱۱٪ فروش ماهانه در کدال اما هزینه زغال‌سنگ حاشیه سود را محدود نگه داشته است.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Zob09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("توافق تحویل ریل ملی در سه‌ماهه پایانی سال", NewsSourceTier.CREDIBLE_MEDIA, ImpactDirection.POSITIVE, "https://irna.ir", 2)
                    ),
                    invalidationAndRisk = "امتیاز هم‌گرایی زیر ۷۵ است؛ شکست ۲٬۲۸۰ ریال سناریوی برگشتی را کاملاً ابطال می‌کند."
                )
            ),
            InstrumentInfo(
                insCode = "2400322364771558",
                ticker = "شستا",
                companyName = "سرمایه‌گذاری تامین اجتماعی",
                marketType = MarketType.BOURSE,
                sectorName = "شرکت‌های چندرشته‌ای صنعتی",
                currentPriceRial = 1_380,
                dailyChangePct = 0.8,
                volumeRatioToMonthly = 1.4,
                buyerPowerRatio = 1.48,
                realMoneyFlowBillionToman = 12.1,
                pe = 6.9,
                sectorPe = 7.2,
                rsi14 = 52.0,
                supportRial = 1_310,
                resistanceRial = 1_650,
                atrStopLossRial = 1_290,
                techScore = 72,
                fundScore = 76,
                newsScore = 70,
                macroScore = 74,
                flowScore = 70,
                rrScore = 76,
                candles = generateCandles(1_380, true, 11),
                codalReports = listOf(
                    CodalReportRow("گزارش صورت وضعیت پرتفوی آذر", "آذر ۱۴۰۵", 16.0, "۱۴۰۵/۰۹/۰۶", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Shasta09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "شستا",
                    technicalSummary = "تراکم قیمتی کم‌نوسان در نزدیکی کف ۶ ماهه؛ مناسب سرمایه‌گذار صبور اما شتاب فعلی کم است.",
                    orderbookFlowSummary = "ورود ۱۲.۱ میلیارد تومان پول حقیقی؛ نقدشوندگی بالا و رفتار محافظه‌کارانه.",
                    fundamentalCodal = CodalEvidence(
                        summary = "نسبت قیمت به NAV حدود ۶۶٪ در آخرین گزارش صورت وضعیت پرتفوی کدال (ارزنده).",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Shasta09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("توزیع سود زیرمجموعه‌های دارویی و پتروشیمی هلدینگ", NewsSourceTier.CREDIBLE_MEDIA, ImpactDirection.POSITIVE, "https://sena.ir", 2)
                    ),
                    invalidationAndRisk = "به دلیل کندی حرکت، سرمایه ممکن است در کوتاه‌مدت قفل بماند؛ حد ضرر ۱٬۲۹۰ ریال است."
                )
            ),
            InstrumentInfo(
                insCode = "19040514831923530",
                ticker = "فارس",
                companyName = "صنایع پتروشیمی خلیج فارس",
                marketType = MarketType.BOURSE,
                sectorName = "محصولات شیمیایی",
                currentPriceRial = 9_850,
                dailyChangePct = 1.7,
                volumeRatioToMonthly = 1.8,
                buyerPowerRatio = 1.88,
                realMoneyFlowBillionToman = 21.6,
                pe = 7.1,
                sectorPe = 7.9,
                rsi14 = 57.0,
                supportRial = 9_320,
                resistanceRial = 11_900,
                atrStopLossRial = 9_190,
                techScore = 81,
                fundScore = 84,
                newsScore = 79,
                macroScore = 80,
                flowScore = 78,
                rrScore = 82,
                candles = generateCandles(9_850, true, 12),
                codalReports = listOf(
                    CodalReportRow("گزارش درآمد زیرمجموعه‌های پتروشیمی", "آذر ۱۴۰۵", 25.3, "۱۴۰۵/۰۹/۰۶", "https://codal.ir/Reports/Decision.aspx?LetterSerial=Fars09")
                ),
                evidence = EvidenceBundle(
                    symbolTicker = "فارس",
                    technicalSummary = "حفظ کانال صعودی هفتگی بالای EMA50 و واکنش قوی به حمایت ۹٬۳۲۰ ریال.",
                    orderbookFlowSummary = "ورود ۲۱.۶ میلیارد تومان پول حقیقی؛ تقاضای حقوقی‌های حامی در کف قیمتی.",
                    fundamentalCodal = CodalEvidence(
                        summary = "رشد ۲۵٪ فروش تجمیعی شرکت‌های زیرمجموعه در گزارش کدال؛ ثبات نرخ ارز نیما/توافقی به نفع هلدینگ.",
                        codalUrl = "https://codal.ir/Reports/Decision.aspx?LetterSerial=Fars09"
                    ),
                    newsAndRumors = listOf(
                        NewsRumorItem("تایید پایداری تامین خوراک گاز پتروشیمی‌های جنوب در کدال", NewsSourceTier.OFFICIAL_CODAL, ImpactDirection.POSITIVE, "https://codal.ir")
                    ),
                    invalidationAndRisk = "شکست حمایت ۹٬۱۹۰ ریال یا افزایش ناگهانی نرخ خوراک گاز پتروشیمی‌ها سناریو را باطل می‌کند."
                )
            )
        )
    }
}
