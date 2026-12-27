package com.example.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.example.data.model.EvidenceBundle
import com.example.data.model.InstrumentInfo
import com.example.data.model.PortfolioLotView
import com.example.data.model.PortfolioSummary
import com.example.ui.components.EvidenceButton
import com.example.ui.components.Glass3DCard
import com.example.ui.components.MetricKeyValueBox
import com.example.ui.components.pnlColor
import com.example.ui.theme.CyanAccent
import com.example.ui.theme.CyanBright
import com.example.ui.theme.DeepNavyBg
import com.example.ui.theme.ElevatedSlate
import com.example.ui.theme.EmeraldAccent
import com.example.ui.theme.GlassBorderSubtle
import com.example.ui.theme.GlassCardBg
import com.example.ui.theme.GoldAccent
import com.example.ui.theme.GoldBright
import com.example.ui.theme.GoldContainer
import com.example.ui.theme.RoseAccent
import com.example.ui.theme.TextMuted
import com.example.ui.theme.TextPrimary
import com.example.ui.theme.TextSecondary
import com.example.util.BourseMath
import com.example.util.CurrencyFormatter
import com.example.util.CurrencyUnit
import com.example.util.JalaliCalendar
import com.example.util.PersianNormalizer

@Composable
fun PortfolioScreen(
    lots: List<PortfolioLotView>,
    summary: PortfolioSummary,
    instruments: List<InstrumentInfo>,
    catalogQuery: String,
    unit: CurrencyUnit,
    isLoading: Boolean,
    onCatalogQueryChange: (String) -> Unit,
    onAddLot: (insCode: String, quantity: Long, priceInSelectedUnit: Long, notes: String) -> Unit,
    onDeleteLot: (Long) -> Unit,
    onOpenSymbol: (String) -> Unit,
    onOpenEvidence: (EvidenceBundle) -> Unit,
    isLiveMode: Boolean = true,
    modifier: Modifier = Modifier
) {
    var showAddForm by remember { mutableStateOf(lots.isEmpty()) }
    var selectedInstrument by remember(instruments) { mutableStateOf(instruments.firstOrNull()) }
    var quantityInput by remember { mutableStateOf("10000") }
    var priceInput by remember(selectedInstrument, unit) {
        val defaultVal = selectedInstrument?.let { inst ->
            if (unit == CurrencyUnit.TOMAN) inst.currentPriceRial / 10L else inst.currentPriceRial
        } ?: 0L
        mutableStateOf(if (defaultVal > 0L) defaultVal.toString() else "")
    }
    var notesInput by remember { mutableStateOf("") }
    var validationError by remember { mutableStateOf<String?>(null) }
    var lotPendingDelete by remember { mutableStateOf<PortfolioLotView?>(null) }

    val parsedQty = PersianNormalizer.toEnglishDigits(quantityInput)
        .filter { it.isDigit() }
        .take(10)
        .toLongOrNull() ?: 0L
    val parsedPrice = PersianNormalizer.toEnglishDigits(priceInput)
        .filter { it.isDigit() }
        .take(10)
        .toLongOrNull() ?: 0L
    val previewRialPrice = if (unit == CurrencyUnit.TOMAN) parsedPrice * 10L else parsedPrice
    val previewBreakEvenRial = BourseMath.breakEvenPriceRial(previewRialPrice)
    val previewFeeRial = BourseMath.estimatedBuyFeeRial(parsedQty, previewRialPrice)
    val unitLabel = if (unit == CurrencyUnit.TOMAN) "تومان" else "ریال"
    val presetQuantities = listOf(5_000L, 10_000L, 25_000L, 50_000L)

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        // Compact Summary + Toggle Button so Father's existing lots stay immediately visible
        item(key = "portfolio_top_action") {
            Glass3DCard(rimColor = GoldAccent) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "سبد پله‌های خرید شما",
                            style = MaterialTheme.typography.titleLarge,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold
                        )
                        Text(
                            text = "ارزش کل: ${CurrencyFormatter.formatCompactMoney(summary.totalValueRial, unit)}",
                            style = MaterialTheme.typography.bodySmall,
                            color = TextSecondary
                        )
                        Text(
                            text = (if (isLiveMode) "منبع داده: سرور FastAPI" else "منبع داده: شبیه‌ساز آزمایشی (فقط دیباگ)") + (summary.generatedAtEpoch?.let {
                                " • آخرین به‌روزرسانی: ${JalaliCalendar.formatEpochToJalaliDateTime(it)}"
                            } ?: ""),
                            style = MaterialTheme.typography.labelSmall,
                            color = CyanBright
                        )
                        if (summary.dataNoteFa != null) {
                            Text(
                                text = summary.dataNoteFa,
                                style = MaterialTheme.typography.labelSmall,
                                color = GoldBright,
                                fontWeight = FontWeight.SemiBold
                            )
                        }
                        if (isLoading) {
                            Text(
                                text = "در حال دریافت پرتفوی از سرور...",
                                style = MaterialTheme.typography.labelSmall,
                                color = CyanAccent
                            )
                        }
                    }
                    Button(
                        onClick = { showAddForm = !showAddForm },
                        enabled = instruments.isNotEmpty() || !showAddForm,
                        modifier = Modifier
                            .height(48.dp)
                            .testTag("toggle_add_lot_form_btn"),
                        shape = RoundedCornerShape(12.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = if (showAddForm) ElevatedSlate else GoldAccent,
                            contentColor = if (showAddForm) TextPrimary else DeepNavyBg
                        )
                    ) {
                        Icon(
                            imageVector = if (showAddForm) Icons.Rounded.Close else Icons.Rounded.Add,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp)
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = if (showAddForm) "بستن فرم" else "پله جدید",
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                }
            }
        }

        // Collapsible Add New Lot Form with Quick Quantity Presets
        item(key = "add_lot_form") {
            AnimatedVisibility(visible = showAddForm) {
                Glass3DCard(
                    rimColor = EmeraldAccent,
                    modifier = Modifier.testTag("add_lot_form_card")
                ) {
                    Text(
                        text = "ثبت پله خرید جدید",
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Text(
                        text = "قیمت‌ها به ریال ذخیره و با واحد انتخابی شما ($unitLabel) نمایش داده می‌شوند.",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    Text(
                        text = "۱. جستجو و انتخاب نماد (از سرور):",
                        style = MaterialTheme.typography.labelLarge,
                        color = TextSecondary
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    OutlinedTextField(
                        value = catalogQuery,
                        onValueChange = onCatalogQueryChange,
                        label = { Text("جستجوی نماد یا نام شرکت") },
                        placeholder = { Text("مثلاً فولاد یا فملی") },
                        singleLine = true,
                        modifier = Modifier
                            .fillMaxWidth()
                            .testTag("lot_symbol_search_input"),
                        shape = RoundedCornerShape(12.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = CyanAccent,
                            unfocusedBorderColor = GlassBorderSubtle,
                            focusedContainerColor = DeepNavyBg,
                            unfocusedContainerColor = DeepNavyBg,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        )
                    )
                    if (instruments.isEmpty()) {
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = "نمادی در دسترس نیست؛ اتصال سرور و توکن API را بررسی کنید.",
                            style = MaterialTheme.typography.labelSmall,
                            color = GoldBright,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(instruments, key = { it.insCode }) { inst ->
                            val isChosen = inst.insCode == selectedInstrument?.insCode
                            Surface(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(12.dp))
                                    .clickable { selectedInstrument = inst }
                                    .testTag("lot_symbol_${inst.ticker}"),
                                color = if (isChosen) GoldContainer else GlassCardBg,
                                shape = RoundedCornerShape(12.dp),
                                border = BorderStroke(
                                    if (isChosen) 1.5.dp else 1.dp,
                                    if (isChosen) GoldAccent else GlassBorderSubtle
                                )
                            ) {
                                Text(
                                    text = inst.ticker,
                                    style = MaterialTheme.typography.titleSmall,
                                    color = if (isChosen) GoldBright else TextPrimary,
                                    fontWeight = FontWeight.Bold,
                                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 9.dp)
                                )
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(12.dp))

                    // Quick Quantity Presets for Effortless Older-Investor Entry
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        presetQuantities.forEach { preset ->
                            val selected = parsedQty == preset
                            Surface(
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(10.dp))
                                    .clickable {
                                        quantityInput = preset.toString()
                                        validationError = null
                                    },
                                color = if (selected) CyanAccent.copy(alpha = 0.22f) else DeepNavyBg,
                                shape = RoundedCornerShape(10.dp),
                                border = BorderStroke(
                                    1.dp,
                                    if (selected) CyanAccent else GlassBorderSubtle
                                )
                            ) {
                                Text(
                                    text = CurrencyFormatter.formatInteger(preset),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = if (selected) CyanBright else TextSecondary,
                                    fontWeight = FontWeight.Bold,
                                    modifier = Modifier.padding(vertical = 8.dp, horizontal = 4.dp)
                                )
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(10.dp))

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        OutlinedTextField(
                            value = quantityInput,
                            onValueChange = {
                                quantityInput = it
                                validationError = null
                            },
                            label = { Text("تعداد سهم") },
                            singleLine = true,
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                            modifier = Modifier
                                .weight(1f)
                                .testTag("lot_quantity_input"),
                            shape = RoundedCornerShape(12.dp),
                            colors = OutlinedTextFieldDefaults.colors(
                                focusedBorderColor = GoldAccent,
                                unfocusedBorderColor = GlassBorderSubtle,
                                focusedContainerColor = DeepNavyBg,
                                unfocusedContainerColor = DeepNavyBg,
                                focusedTextColor = TextPrimary,
                                unfocusedTextColor = TextPrimary
                            )
                        )
                        OutlinedTextField(
                            value = priceInput,
                            onValueChange = {
                                priceInput = it
                                validationError = null
                            },
                            label = { Text("قیمت خرید ($unitLabel)") },
                            singleLine = true,
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                            modifier = Modifier
                                .weight(1f)
                                .testTag("lot_price_input"),
                            shape = RoundedCornerShape(12.dp),
                            colors = OutlinedTextFieldDefaults.colors(
                                focusedBorderColor = GoldAccent,
                                unfocusedBorderColor = GlassBorderSubtle,
                                focusedContainerColor = DeepNavyBg,
                                unfocusedContainerColor = DeepNavyBg,
                                focusedTextColor = TextPrimary,
                                unfocusedTextColor = TextPrimary
                            )
                        )
                    }

                    Spacer(modifier = Modifier.height(10.dp))

                    OutlinedTextField(
                        value = notesInput,
                        onValueChange = { notesInput = it },
                        label = { Text("یادداشت اختیاری (مثلاً پله اول)") },
                        singleLine = true,
                        modifier = Modifier
                            .fillMaxWidth()
                            .testTag("lot_notes_input"),
                        shape = RoundedCornerShape(12.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = CyanAccent,
                            unfocusedBorderColor = GlassBorderSubtle,
                            focusedContainerColor = DeepNavyBg,
                            unfocusedContainerColor = DeepNavyBg,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        )
                    )

                    if (parsedQty > 0L && parsedPrice > 0L) {
                        Spacer(modifier = Modifier.height(10.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            MetricKeyValueBox(
                                label = "کارمزد خرید برآوردی",
                                value = CurrencyFormatter.formatPrice(previewFeeRial, unit),
                                valueColor = GoldBright,
                                modifier = Modifier.weight(1f)
                            )
                            MetricKeyValueBox(
                                label = "نقطه سربه‌سر (۱.۲۵٪)",
                                value = CurrencyFormatter.formatPrice(previewBreakEvenRial, unit),
                                valueColor = CyanAccent,
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }

                    if (validationError != null) {
                        Spacer(modifier = Modifier.height(8.dp))
                        Text(
                            text = validationError!!,
                            style = MaterialTheme.typography.labelLarge,
                            color = RoseAccent
                        )
                    }

                    Spacer(modifier = Modifier.height(14.dp))

                    Button(
                        onClick = {
                            val chosen = selectedInstrument
                            if (parsedQty <= 0L || parsedPrice <= 0L || chosen == null) {
                                validationError = "لطفاً نماد، تعداد و قیمت معتبر وارد کنید."
                            } else {
                                onAddLot(chosen.insCode, parsedQty, parsedPrice, notesInput)
                                notesInput = ""
                                validationError = null
                                showAddForm = false
                            }
                        },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(50.dp)
                            .testTag("submit_add_lot_btn"),
                        shape = RoundedCornerShape(14.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = EmeraldAccent,
                            contentColor = DeepNavyBg
                        )
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Add,
                            contentDescription = null,
                            modifier = Modifier.size(20.dp)
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "ذخیره پله خرید در سبد",
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                }
            }
        }

        // Registered Lots List Header
        item(key = "lots_list_header") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "پله‌های ثبت‌شده (${PersianNormalizer.toPersianDigits(lots.size.toString())})",
                    style = MaterialTheme.typography.titleLarge,
                    color = TextPrimary,
                    fontWeight = FontWeight.ExtraBold
                )
                Text(
                    text = if (summary.holdings.isEmpty()) "سود خالص کل: —" else "سود خالص کل: ${CurrencyFormatter.formatPercent(summary.totalNetPnlPct)}",
                    style = MaterialTheme.typography.labelLarge,
                    color = if (summary.holdings.isEmpty()) TextMuted else pnlColor(summary.totalNetPnlPct),
                    fontWeight = FontWeight.Bold
                )
            }
        }

        if (lots.isEmpty()) {
            item(key = "empty_lots") {
                Glass3DCard(
                    rimColor = GoldAccent.copy(alpha = 0.5f),
                    modifier = Modifier.testTag("empty_portfolio_card")
                ) {
                    Text(
                        text = "هنوز داده‌ای ثبت نشده",
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = if (summary.dataNoteFa != null && summary.dataNoteFa.contains("خطا")) {
                            summary.dataNoteFa
                        } else {
                            "پله‌های خرید خود را از فرم بالا ثبت کنید تا در سرور ذخیره شود و حد ضرر آن محاسبه گردد."
                        },
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (summary.dataNoteFa != null && summary.dataNoteFa.contains("خطا")) RoseAccent else TextSecondary
                    )
                }
            }
        }

        items(lots, key = { it.id }) { lot ->
            val inst = instruments.firstOrNull { it.insCode == lot.insCode }
            val holding = summary.holdings.firstOrNull { it.insCode == lot.insCode }
            val currentPrice: Long? = holding?.takeIf { it.priceAvailable }?.currentPriceRial
            val netPnlPct: Double? = currentPrice?.let { BourseMath.netProfitLossPct(lot.buyPriceRial, it) }
            val breakEven = BourseMath.breakEvenPriceRial(lot.buyPriceRial)

            Glass3DCard(
                rimColor = (netPnlPct?.let { pnlColor(it) } ?: GoldAccent).copy(alpha = 0.55f),
                onClick = { onOpenSymbol(lot.insCode) },
                modifier = Modifier.testTag("portfolio_lot_item_${lot.id}")
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column {
                        Text(
                            text = "${lot.ticker} — ${CurrencyFormatter.formatInteger(lot.quantity)} سهم",
                            style = MaterialTheme.typography.titleMedium,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold
                        )
                        Text(
                            text = "تاریخ خرید: ${JalaliCalendar.formatEpochToJalali(lot.buyDateEpoch)}",
                            style = MaterialTheme.typography.labelSmall,
                            color = TextMuted
                        )
                    }
                    IconButton(
                        onClick = { lotPendingDelete = lot },
                        modifier = Modifier.testTag("delete_lot_${lot.id}")
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.DeleteOutline,
                            contentDescription = "حذف پله خرید",
                            tint = RoseAccent
                        )
                    }
                }

                Spacer(modifier = Modifier.height(8.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    MetricKeyValueBox(
                        label = "قیمت خرید",
                        value = CurrencyFormatter.formatPrice(lot.buyPriceRial, unit, false),
                        modifier = Modifier.weight(1f)
                    )
                    MetricKeyValueBox(
                        label = "سربه‌سر واقعی",
                        value = CurrencyFormatter.formatPrice(breakEven, unit, false),
                        valueColor = GoldBright,
                        modifier = Modifier.weight(1f)
                    )
                    MetricKeyValueBox(
                        label = "بازده خالص",
                        value = CurrencyFormatter.formatPercentOrDash(netPnlPct),
                        valueColor = pnlColor(netPnlPct ?: 0.0),
                        modifier = Modifier.weight(0.9f)
                    )
                }

                Spacer(modifier = Modifier.height(8.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    MetricKeyValueBox(
                        label = "قیمت روز (سرور)",
                        value = CurrencyFormatter.formatPriceOrDash(currentPrice, unit, false),
                        valueColor = TextPrimary,
                        modifier = Modifier.weight(1f)
                    )
                    MetricKeyValueBox(
                        label = "حد ضرر ثبت‌شده",
                        value = lot.stopLossRial?.let { CurrencyFormatter.formatPrice(it, unit, false) } ?: "بدون حد ضرر",
                        valueColor = if (lot.stopLossRial != null) RoseAccent else GoldBright,
                        modifier = Modifier.weight(1f)
                    )
                }

                if (currentPrice == null) {
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = holding?.priceUnavailableReasonFa
                            ?: "قیمت لحظه‌ای این نماد از سرور در دسترس نیست؛ بازده محاسبه نمی‌شود.",
                        style = MaterialTheme.typography.labelSmall,
                        color = GoldBright,
                        fontWeight = FontWeight.SemiBold
                    )
                }
                if (lot.stopLossRial == null) {
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = "این لات بدون حد ضرر ذخیره شده است (تاریخچه کندل قبل از خرید در دسترس نبود).",
                        style = MaterialTheme.typography.labelSmall,
                        color = GoldBright
                    )
                }

                if (lot.notes.isNotBlank()) {
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = "یادداشت: ${lot.notes}",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary
                    )
                }

                val evidenceBundle = holding?.evidence ?: inst?.evidence
                if (evidenceBundle != null) {
                    Spacer(modifier = Modifier.height(10.dp))
                    EvidenceButton(
                        onClick = { onOpenEvidence(evidenceBundle) },
                        modifier = Modifier.fillMaxWidth(),
                        tag = "lot_evidence_${lot.id}"
                    )
                }
            }
        }

        item { Spacer(modifier = Modifier.height(14.dp)) }
    }

    lotPendingDelete?.let { lotToDelete ->
        AlertDialog(
            onDismissRequest = { lotPendingDelete = null },
            containerColor = ElevatedSlate,
            titleContentColor = TextPrimary,
            textContentColor = TextSecondary,
            title = {
                Text(
                    text = "حذف پله خرید ${lotToDelete.ticker}",
                    fontWeight = FontWeight.ExtraBold
                )
            },
            text = {
                Text(
                    text = "آیا از حذف پله ${CurrencyFormatter.formatInteger(lotToDelete.quantity)} سهمی ${lotToDelete.ticker} از سبد خود مطمئن هستید؟"
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        onDeleteLot(lotToDelete.id)
                        lotPendingDelete = null
                    },
                    modifier = Modifier.testTag("confirm_delete_lot_btn")
                ) {
                    Text("بله، حذف شود", color = RoseAccent, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton(
                    onClick = { lotPendingDelete = null },
                    modifier = Modifier.testTag("cancel_delete_lot_btn")
                ) {
                    Text("انصراف", color = TextSecondary)
                }
            }
        )
    }
}
