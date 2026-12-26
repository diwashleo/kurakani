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
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.kurakani

class MainActivity : ComponentActivity() {
    private enum class Tab(val title: String, val icon: Int) {
        SETUP("Setup", R.drawable.ic_setup),
        TRY("Try it", R.drawable.ic_listening),
        SETTINGS("Settings", R.drawable.ic_settings),
    }

    private var tab by mutableStateOf(Tab.SETUP)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        tab = savedInstanceState?.getString(TAB)?.let(Tab::valueOf) ?: if (Access.allDone(this)) Tab.TRY else Tab.SETUP
        choose(intent)
        setContent {
            KurakaniTheme {
                Scaffold(
                    bottomBar = {
                        NavigationBar {
                            for (one in Tab.entries) {
                                NavigationBarItem(
                                    selected = tab == one, onClick = { tab = one },
                                    icon = { Icon(painterResource(one.icon), contentDescription = null) },
                                    label = { Text(one.title) },
                                )
                            }
                        }
                    },
                ) { padding ->
                    val inside = Modifier.padding(padding).consumeWindowInsets(padding).imePadding()
                    when (tab) {
                        Tab.SETUP -> SetupPage(inside, onKeys = { tab = Tab.SETTINGS }, onTry = { tab = Tab.TRY })
                        Tab.TRY -> TryPage(kurakani, inside, onPage = ::go)
                        Tab.SETTINGS -> SettingsPage(kurakani, inside)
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

        fun open(context: Context, page: Message.Page): Intent = Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(PAGE, page.name)
    }
}
