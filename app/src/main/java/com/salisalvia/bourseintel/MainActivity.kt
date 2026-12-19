package com.salisalvia.bourseintel

import android.graphics.Color as AndroidColor
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AccountBalanceWallet
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.LocalFireDepartment
import androidx.compose.material.icons.outlined.MonitorHeart
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.rounded.AccountBalanceWallet
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LocalFireDepartment
import androidx.compose.material.icons.rounded.MonitorHeart
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.NavigationRailItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.salisalvia.bourseintel.ui.components.EvidenceBottomSheet
import com.salisalvia.bourseintel.ui.components.LuminousBeacon
import com.salisalvia.bourseintel.ui.components.fintechAmbientBackground
import com.salisalvia.bourseintel.ui.screens.DashboardScreen
import com.salisalvia.bourseintel.ui.screens.HotPicksScreen
import com.salisalvia.bourseintel.ui.screens.LedgerAndHealthScreen
import com.salisalvia.bourseintel.ui.screens.PortfolioScreen
import com.salisalvia.bourseintel.ui.screens.SymbolSearchScreen
import com.salisalvia.bourseintel.ui.theme.BourseIntelligenceTheme
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.DeepNavyBg
import com.salisalvia.bourseintel.ui.theme.DividerSubtle
import com.salisalvia.bourseintel.ui.theme.ElevatedSlate
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GlassCardHighlight
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.GoldBright
import com.salisalvia.bourseintel.ui.theme.GoldContainer
import com.salisalvia.bourseintel.ui.theme.SpecularWhiteTop
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.util.CurrencyUnit
import com.salisalvia.bourseintel.util.JalaliCalendar
import com.salisalvia.bourseintel.viewmodel.BourseViewModel
import com.salisalvia.bourseintel.viewmodel.MainTab
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(AndroidColor.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(AndroidColor.TRANSPARENT)
        )
        setContent {
            BourseIntelligenceTheme {
                BourseIntelligenceApp()
            }
        }
    }
}

@Composable
fun BourseIntelligenceApp(
    viewModel: BourseViewModel = viewModel()
) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    val selectedTab by viewModel.selectedTab.collectAsStateWithLifecycle()
    val portfolioSummary by viewModel.portfolioSummary.collectAsStateWithLifecycle()
    val activeLots by viewModel.activeLots.collectAsStateWithLifecycle()
    val searchQuery by viewModel.searchQuery.collectAsStateWithLifecycle()
    val searchResults by viewModel.searchResults.collectAsStateWithLifecycle()
    val symbolAnalysisState by viewModel.selectedSymbolAnalysis.collectAsStateWithLifecycle()
    val hotPicksState by viewModel.hotPicksState.collectAsStateWithLifecycle()
    val ledger by viewModel.ledgerPerformance.collectAsStateWithLifecycle()
    val systemHealth by viewModel.systemHealth.collectAsStateWithLifecycle()
    val isCheckingHealth by viewModel.isCheckingHealth.collectAsStateWithLifecycle()
    val activeEvidence by viewModel.activeEvidence.collectAsStateWithLifecycle()
    val pendingPortfolioInsCode by viewModel.pendingPortfolioInsCode.collectAsStateWithLifecycle()

    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    fun showToast(message: String) {
        scope.launch {
            snackbarHostState.currentSnackbarData?.dismiss()
            snackbarHostState.showSnackbar(
                message = message,
                duration = SnackbarDuration.Short
            )
        }
    }

    // Back press on secondary tabs returns smoothly to Dashboard (Home)
    BackHandler(enabled = selectedTab != MainTab.HOME) {
        viewModel.selectTab(MainTab.HOME)
    }

    BoxWithConstraints(
        modifier = Modifier
            .fillMaxSize()
            .fintechAmbientBackground()
    ) {
        val useNavigationRail = maxWidth >= 700.dp

        Scaffold(
            containerColor = Color.Transparent,
            contentWindowInsets = WindowInsets(0, 0, 0, 0),
            snackbarHost = {
                SnackbarHost(hostState = snackbarHostState) { data ->
                    Snackbar(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                        shape = RoundedCornerShape(16.dp),
                        containerColor = GlassCardHighlight,
                        contentColor = TextPrimary,
                        actionContentColor = GoldBright
                    ) {
                        Text(
                            text = data.visuals.message,
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }
            },
            topBar = {
                BourseTopHeader(
                    unit = settings.currencyUnit,
                    isLiveMode = settings.isLiveFastApiMode,
                    onToggleUnit = {
                        val nextLabel = if (settings.currencyUnit == CurrencyUnit.TOMAN) "ریال" else "تومان"
                        viewModel.toggleCurrencyUnit()
                        showToast("واحد نمایش قیمت‌ها به «$nextLabel» تغییر کرد.")
                    },
                    onOpenHealthTab = { viewModel.selectTab(MainTab.LEDGER_HEALTH) }
                )
            },
            bottomBar = {
                if (!useNavigationRail) {
                    BourseBottomNavBar(
                        selectedTab = selectedTab,
                        onSelectTab = { viewModel.selectTab(it) }
                    )
                }
            }
        ) { innerPadding ->
            Row(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
            ) {
                if (useNavigationRail) {
                    BourseNavRail(
                        selectedTab = selectedTab,
                        onSelectTab = { viewModel.selectTab(it) }
                    )
                }

                Box(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.TopCenter
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxHeight()
                            .widthIn(max = 760.dp)
                            .fillMaxWidth()
                    ) {
                        AnimatedContent(
                            targetState = selectedTab,
                            transitionSpec = {
                                (fadeIn(animationSpec = tween(220)) +
                                    slideInVertically(animationSpec = tween(220)) { it / 28 })
                                    .togetherWith(fadeOut(animationSpec = tween(150)))
                            },
                            label = "main_tab_transition"
                        ) { tab ->
                            when (tab) {
                                MainTab.HOME -> DashboardScreen(
                                    summary = portfolioSummary,
                                    unit = settings.currencyUnit,
                                    showOnboarding = !settings.onboardingSeen,
                                    onDismissOnboarding = { viewModel.dismissOnboarding() },
                                    onQuickAddHolding = { viewModel.selectTab(MainTab.PORTFOLIO) },
                                    onGoToSearch = { viewModel.selectTab(MainTab.SEARCH) },
                                    onDiscoverHotPicks = { viewModel.openHotPicksAndScan(force = true) },
                                    onOpenSymbol = { viewModel.openSymbolAnalysis(it) },
                                    onOpenEvidence = { viewModel.openEvidence(it) }
                                )
                                MainTab.HOT_PICKS -> HotPicksScreen(
                                    state = hotPicksState,
                                    unit = settings.currencyUnit,
                                    onRescan = { viewModel.startLiveHotPicksScan(force = true) },
                                    onSelectHorizon = { viewModel.selectHorizon(it) },
                                    onOpenEvidence = { viewModel.openEvidence(it) },
                                    onOpenFullAnalysis = { viewModel.openSymbolAnalysis(it) }
                                )
                                MainTab.SEARCH -> SymbolSearchScreen(
                                    searchQuery = searchQuery,
                                    searchResults = searchResults,
                                    analysis = symbolAnalysisState.analysis,
                                    analysisErrorFa = symbolAnalysisState.errorMessageFa,
                                    analysisLoading = symbolAnalysisState.isLoading,
                                    isLiveMode = settings.isLiveFastApiMode,
                                    unit = settings.currencyUnit,
                                    onQueryChange = { viewModel.updateSearchQuery(it) },
                                    onSelectSymbol = { viewModel.openSymbolAnalysis(it) },
                                    onAddToPortfolio = {
                                        symbolAnalysisState.analysis?.instrument?.insCode?.let {
                                            viewModel.prepareAddToPortfolio(it)
                                        }
                                    },
                                    onOpenEvidence = { viewModel.openEvidence(it) }
                                )
                                MainTab.PORTFOLIO -> PortfolioScreen(
                                    lots = activeLots,
                                    summary = portfolioSummary,
                                    instruments = viewModel.portfolioInstruments(),
                                    isLiveMode = settings.isLiveFastApiMode,
                                    preselectedInsCode = pendingPortfolioInsCode,
                                    onPrefillConsumed = { viewModel.consumePendingPortfolioInsCode() },
                                    unit = settings.currencyUnit,
                                    onAddLot = { insCode, qty, price, notes ->
                                        viewModel.addPortfolioLot(insCode, qty, price, notes)
                                        showToast("پله خرید جدید با موفقیت در سبد ثبت شد.")
                                    },
                                    onDeleteLot = {
                                        viewModel.deleteLot(it)
                                        showToast("پله خرید از سبد حذف شد.")
                                    },
                                    onOpenSymbol = { viewModel.openSymbolAnalysis(it) },
                                    onOpenEvidence = { viewModel.openEvidence(it) }
                                )
                                MainTab.LEDGER_HEALTH -> LedgerAndHealthScreen(
                                    ledger = ledger,
                                    health = systemHealth,
                                    settings = settings,
                                    isCheckingHealth = isCheckingHealth,
                                    onToggleCurrencyUnit = {
                                        val nextLabel = if (settings.currencyUnit == CurrencyUnit.TOMAN) "ریال" else "تومان"
                                        viewModel.toggleCurrencyUnit()
                                        showToast("واحد نمایش به «$nextLabel» تغییر کرد.")
                                    },
                                    onToggleLiveFastApi = { enabled ->
                                        viewModel.setLiveFastApiMode(enabled)
                                        showToast(
                                            if (enabled) "اتصال زنده به سرور FastAPI فعال شد."
                                            else "حالت شبیه‌ساز آفلاین بورس فعال شد."
                                        )
                                    },
                                    onSaveServerUrl = { url ->
                                        viewModel.updateServerBaseUrl(url)
                                        showToast("آدرس سرور ذخیره و تست اتصال اجرا شد.")
                                    },
                                    onRefreshHealth = {
                                        viewModel.refreshSystemHealth()
                                        showToast("وضعیت سلامت سرویس‌ها به‌روزرسانی شد.")
                                    }
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    // Global Evidence Drawer (🔍 شواهد) accessible from every screen
    activeEvidence?.let { bundle ->
        EvidenceBottomSheet(
            evidence = bundle,
            onDismiss = { viewModel.dismissEvidence() }
        )
    }
}

@Composable
private fun BourseTopHeader(
    unit: CurrencyUnit,
    isLiveMode: Boolean,
    onToggleUnit: () -> Unit,
    onOpenHealthTab: () -> Unit
) {
    Surface(
        color = ElevatedSlate.copy(alpha = 0.96f),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .statusBarsPadding()
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(
                    modifier = Modifier
                        .weight(1f)
                        .padding(end = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Box(
                        modifier = Modifier
                            .size(44.dp)
                            .clip(RoundedCornerShape(14.dp))
                            .background(
                                Brush.linearGradient(
                                    colors = listOf(GoldContainer, CyanAccent.copy(alpha = 0.16f))
                                )
                            )
                            .border(1.dp, GoldAccent.copy(alpha = 0.7f), RoundedCornerShape(14.dp)),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Shield,
                            contentDescription = null,
                            tint = GoldBright,
                            modifier = Modifier.size(25.dp)
                        )
                    }
                    Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                        Text(
                            text = "اینیکی واسه باباعه - تحلیلگر شخصی",
                            style = MaterialTheme.typography.titleMedium,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                        Text(
                            text = "«ی تیم تحلیلگر ، واسه خودت»",
                            style = MaterialTheme.typography.bodySmall,
                            color = GoldBright,
                            fontWeight = FontWeight.Medium,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }

                // Segmented Global Toman / Rial Toggle Pill (48dp touch target)
                Surface(
                    modifier = Modifier
                        .height(48.dp)
                        .clip(RoundedCornerShape(14.dp))
                        .clickable(onClick = onToggleUnit)
                        .testTag("global_unit_toggle"),
                    color = DeepNavyBg,
                    shape = RoundedCornerShape(14.dp),
                    border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.5f))
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 4.dp, vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(2.dp)
                    ) {
                        UnitPillChip("تومان", selected = unit == CurrencyUnit.TOMAN)
                        UnitPillChip("ریال", selected = unit == CurrencyUnit.RIAL)
                    }
                }
            }

            // Sleek Secondary Status Strip: Jalali Date + Connection Mode
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(DeepNavyBg.copy(alpha = 0.55f))
                    .clickable(onClick = onOpenHealthTab)
                    .padding(horizontal = 16.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    LuminousBeacon(
                        color = if (isLiveMode) EmeraldAccent else CyanAccent,
                        size = 12.dp
                    )
                    Text(
                        text = "${JalaliCalendar.todayJalaliLabel()} • ${if (isLiveMode) "سرور زنده FastAPI" else "شبیه‌ساز بورس تهران"}",
                        style = MaterialTheme.typography.labelSmall,
                        color = if (isLiveMode) EmeraldAccent else CyanAccent,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
                Text(
                    text = "تست اتصال ←",
                    style = MaterialTheme.typography.labelSmall,
                    color = TextMuted
                )
            }

            HorizontalDivider(color = DividerSubtle)
        }
    }
}

@Composable
private fun UnitPillChip(label: String, selected: Boolean) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .background(if (selected) GoldAccent else Color.Transparent)
            .padding(horizontal = 9.dp, vertical = 7.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            color = if (selected) DeepNavyBg else TextMuted,
            fontWeight = FontWeight.ExtraBold
        )
    }
}

private fun tabIcons(tab: MainTab): Pair<ImageVector, ImageVector> = when (tab) {
    MainTab.HOME -> Icons.Rounded.Home to Icons.Outlined.Home
    MainTab.HOT_PICKS -> Icons.Rounded.LocalFireDepartment to Icons.Outlined.LocalFireDepartment
    MainTab.SEARCH -> Icons.Rounded.Search to Icons.Outlined.Search
    MainTab.PORTFOLIO -> Icons.Rounded.AccountBalanceWallet to Icons.Outlined.AccountBalanceWallet
    MainTab.LEDGER_HEALTH -> Icons.Rounded.MonitorHeart to Icons.Outlined.MonitorHeart
}

@Composable
private fun BourseBottomNavBar(
    selectedTab: MainTab,
    onSelectTab: (MainTab) -> Unit
) {
    Column {
        HorizontalDivider(color = SpecularWhiteTop, thickness = 0.8.dp)
        NavigationBar(
            containerColor = ElevatedSlate,
            contentColor = TextPrimary,
            windowInsets = WindowInsets.navigationBars,
            tonalElevation = 10.dp
        ) {
            MainTab.entries.forEach { tab ->
                val selected = selectedTab == tab
                val (filledIcon, outlinedIcon) = tabIcons(tab)
                NavigationBarItem(
                    selected = selected,
                    onClick = { onSelectTab(tab) },
                    modifier = Modifier.testTag("nav_tab_${tab.route}"),
                    icon = {
                        Icon(
                            imageVector = if (selected) filledIcon else outlinedIcon,
                            contentDescription = tab.labelFa
                        )
                    },
                    label = {
                        Text(
                            text = tab.labelFa,
                            style = MaterialTheme.typography.labelSmall,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium
                        )
                    },
                    colors = NavigationBarItemDefaults.colors(
                        selectedIconColor = DeepNavyBg,
                        selectedTextColor = GoldBright,
                        indicatorColor = GoldAccent,
                        unselectedIconColor = TextMuted,
                        unselectedTextColor = TextMuted
                    )
                )
            }
        }
    }
}

@Composable
private fun BourseNavRail(
    selectedTab: MainTab,
    onSelectTab: (MainTab) -> Unit
) {
    NavigationRail(
        containerColor = ElevatedSlate,
        contentColor = TextPrimary
    ) {
        Spacer(modifier = Modifier.height(12.dp))
        MainTab.entries.forEach { tab ->
            val selected = selectedTab == tab
            val (filledIcon, outlinedIcon) = tabIcons(tab)
            NavigationRailItem(
                selected = selected,
                onClick = { onSelectTab(tab) },
                modifier = Modifier.testTag("rail_tab_${tab.route}"),
                icon = {
                    Icon(
                        imageVector = if (selected) filledIcon else outlinedIcon,
                        contentDescription = tab.labelFa
                    )
                },
                label = {
                    Text(
                        text = tab.labelFa,
                        style = MaterialTheme.typography.labelSmall,
                        maxLines = 1
                    )
                },
                colors = NavigationRailItemDefaults.colors(
                    selectedIconColor = DeepNavyBg,
                    selectedTextColor = GoldBright,
                    indicatorColor = GoldAccent,
                    unselectedIconColor = TextMuted,
                    unselectedTextColor = TextMuted
                )
            )
        }
    }
}
