package io.github.diwashleo.kurakani.ui

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.kurakani
import kotlinx.coroutines.delay

enum class Tab(val title: String, val icon: Int) {
    SETUP("Setup", R.drawable.ic_setup),
    TRY("Try it", R.drawable.ic_listening),
    SETTINGS("Settings", R.drawable.ic_settings),
}

/** What is around every page: the bar at the bottom. */
@Composable
fun Frame(tab: Tab, onTab: (Tab) -> Unit, page: @Composable (Modifier) -> Unit) {
    Scaffold(
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainer) {
                for (one in Tab.entries) {
                    NavigationBarItem(
                        selected = tab == one, onClick = { onTab(one) },
                        icon = { Icon(painterResource(one.icon), contentDescription = null) },
                        label = { Text(one.title) },
                    )
                }
            }
        },
    ) { padding -> page(Modifier.padding(padding).consumeWindowInsets(padding).imePadding()) }
}

class MainActivity : ComponentActivity() {
    private var tab by mutableStateOf(Tab.SETUP)
    private var toKeys by mutableStateOf(false)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        tab = savedInstanceState?.getString(TAB)?.let(Tab::valueOf) ?: if (Access.allDone(this)) Tab.TRY else Tab.SETUP
        choose(intent)
        setContent {
            KurakaniTheme {
                // Leads to the page that helps if Android has not started the service, for example after an update.
                LaunchedEffect(Unit) {
                    delay(PATIENCE_MS)
                    if (Access.accessibility(this@MainActivity) && !KurakaniService.running.value) tab = Tab.SETUP
                }
                Frame(tab, onTab = { tab = it }) { inside ->
                    when (tab) {
                        Tab.SETUP -> SetupPage(inside, onTry = { tab = Tab.TRY })
                        Tab.TRY -> TryPage(kurakani, inside, onPage = ::go)
                        Tab.SETTINGS -> SettingsPage(kurakani, inside, toKeys, onKeysShown = { toKeys = false })
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        choose(intent)
    }

    private fun choose(intent: Intent) {
        intent.getStringExtra(PAGE)?.let { name -> Message.Page.entries.find { it.name == name } }?.let(::go)
    }

    private fun go(page: Message.Page) {
        tab = if (page == Message.Page.SETUP) Tab.SETUP else Tab.SETTINGS
        toKeys = page == Message.Page.SETTINGS
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(TAB, tab.name)
    }

    override fun onStop() {
        super.onStop()
        TryClient.stop(kurakani)
    }

    companion object {
        private const val TAB = "tab"
        private const val PAGE = "page"

        /** Android starts the app first, and the service a moment later. */
        const val PATIENCE_MS = 5000L

        fun open(context: Context, page: Message.Page): Intent = Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(PAGE, page.name)
    }
}
