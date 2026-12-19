package com.salisalvia.bourseintel.ui.screens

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
import androidx.compose.runtime.LaunchedEffect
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
import com.salisalvia.bourseintel.data.local.PortfolioLotEntity
import com.salisalvia.bourseintel.data.model.EvidenceBundle
import com.salisalvia.bourseintel.data.model.InstrumentInfo
import com.salisalvia.bourseintel.data.model.PortfolioSummary
import com.salisalvia.bourseintel.ui.components.EvidenceButton
import com.salisalvia.bourseintel.ui.components.Glass3DCard
import com.salisalvia.bourseintel.ui.components.MetricKeyValueBox
import com.salisalvia.bourseintel.ui.components.pnlColor
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.CyanBright
import com.salisalvia.bourseintel.ui.theme.DeepNavyBg
import com.salisalvia.bourseintel.ui.theme.ElevatedSlate
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GlassBorderSubtle
import com.salisalvia.bourseintel.ui.theme.GlassCardBg
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.GoldBright
import com.salisalvia.bourseintel.ui.theme.GoldContainer
import com.salisalvia.bourseintel.ui.theme.RoseAccent
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.ui.theme.TextSecondary
import com.salisalvia.bourseintel.util.BourseMath
import com.salisalvia.bourseintel.util.CurrencyFormatter
import com.salisalvia.bourseintel.util.CurrencyUnit
import com.salisalvia.bourseintel.util.JalaliCalendar
import com.salisalvia.bourseintel.util.PersianNormalizer

@Composable
fun PortfolioScreen(
    lots: List<PortfolioLotEntity>,
    summary: PortfolioSummary,
    instruments: List<InstrumentInfo>,
    unit: CurrencyUnit,
    isLiveMode: Boolean = false,
    preselectedInsCode: String? = null,
    onPrefillConsumed: () -> Unit = {},
    onAddLot: (insCode: String, quantity: Long, priceInSelectedUnit: Long, notes: String) -> Unit,
    onDeleteLot: (Long) -> Unit,
    onOpenSymbol: (String) -> Unit,
    onOpenEvidence: (EvidenceBundle) -> Unit,
    modifier: Modifier = Modifier
) {
    var showAddForm by remember { mutableStateOf(lots.isEmpty()) }
    var selectedInstrument by remember(instruments) { mutableStateOf(instruments.firstOrNull()) }
    var quantityInput by remember { mutableStateOf("10000") }
    var priceInput by remember(selectedInstrument, unit) {
        val defaultVal = if (unit == CurrencyUnit.TOMAN) {
            (selectedInstrument?.currentPriceRial ?: 0L) / 10L
        } else {
            selectedInstrument?.currentPriceRial ?: 0L
        }
        mutableStateOf(defaultVal.toString())
    }
    var notesInput by remember { mutableStateOf("") }
    var validationError by remember { mutableStateOf<String?>(null) }
    var lotPendingDelete by remember { mutableStateOf<PortfolioLotEntity?>(null) }

    LaunchedEffect(preselectedInsCode, instruments) {
        val code = preselectedInsCode ?: return@LaunchedEffect
        val target = instruments.firstOrNull { it.insCode == code }
        if (target != null) {
            selectedInstrument = target
            showAddForm = true
        }
        onPrefillConsumed()
    }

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
                            text = if (summary.noticeFa != null) {
                                "ارزش کل: در انتظار داده زنده سرور"
                            } else {
                                "ارزش کل: ${CurrencyFormatter.formatCompactMoney(summary.totalValueRial, unit)}"
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = TextSecondary
                        )
                    }
                    Button(
                        onClick = { showAddForm = !showAddForm },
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

        if (summary.noticeFa != null) {
            item(key = "portfolio_live_notice") {
                Glass3DCard(rimColor = RoseAccent) {
                    Text(
                        text = "داده زنده سبد در دسترس نیست",
                        style = MaterialTheme.typography.titleMedium,
                        color = RoseAccent,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = summary.noticeFa,
                        style = MaterialTheme.typography.bodyMedium,
                        color = TextSecondary
                    )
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
                        text = "۱. انتخاب نماد:",
                        style = MaterialTheme.typography.labelLarge,
                        color = TextSecondary
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    if (instruments.isEmpty()) {
                        Text(
                            text = if (isLiveMode) {
                                "هنوز نماد زنده‌ای از سرور دریافت نشده است. ابتدا از تب «جستجو» یک نماد را جستجو و تحلیل کنید، سپس دکمه «ثبت یا ویرایش این سهم در سبد من» را بزنید."
                            } else {
                                "فهرست نمادها خالی است."
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = GoldBright
                        )
                    } else {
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
                            if (chosen == null) {
                                validationError = "ابتدا یک نماد از فهرست انتخاب کنید."
                            } else if (parsedQty <= 0L || parsedPrice <= 0L) {
                                validationError = "لطفاً تعداد و قیمت معتبر وارد کنید."
                            } else {
                                onAddLot(chosen.insCode, parsedQty, parsedPrice, notesInput)
                                notesInput = ""
                                validationError = null
                                showAddForm = false
                            }
                        },
                        enabled = selectedInstrument != null,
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
                    text = if (summary.noticeFa != null) {
                        "سود خالص کل: —"
                    } else {
                        "سود خالص کل: ${CurrencyFormatter.formatPercent(summary.totalNetPnlPct)}"
                    },
                    style = MaterialTheme.typography.labelLarge,
                    color = if (summary.noticeFa != null) TextMuted else pnlColor(summary.totalNetPnlPct),
                    fontWeight = FontWeight.Bold
                )
            }
        }

        items(lots, key = { it.id }) { lot ->
            val inst = instruments.firstOrNull { it.insCode == lot.insCode }
            val liveHolding = if (isLiveMode) {
                summary.holdings.firstOrNull { it.insCode == lot.insCode }
            } else null
            val currentPrice = if (isLiveMode) {
                liveHolding?.currentPriceRial ?: lot.buyPriceRial
            } else {
                inst?.currentPriceRial ?: lot.buyPriceRial
            }
            val netPnlPct: Double? = if (isLiveMode) {
                liveHolding?.netPnlPct
            } else {
                BourseMath.netProfitLossPct(lot.buyPriceRial, currentPrice)
            }
            val breakEven = BourseMath.breakEvenPriceRial(lot.buyPriceRial)
            val evidenceBundle = inst?.evidence ?: liveHolding?.evidence

            Glass3DCard(
                rimColor = if (netPnlPct != null) pnlColor(netPnlPct).copy(alpha = 0.55f) else GlassBorderSubtle,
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
                        value = netPnlPct?.let { CurrencyFormatter.formatPercent(it) } ?: "—",
                        valueColor = netPnlPct?.let { pnlColor(it) } ?: TextMuted,
                        modifier = Modifier.weight(0.9f)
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
