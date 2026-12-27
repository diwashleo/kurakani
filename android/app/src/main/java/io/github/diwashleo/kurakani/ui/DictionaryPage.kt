package io.github.diwashleo.kurakani.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.diwashleo.kurakani.KurakaniApp
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.text.Dictionary
import io.github.diwashleo.kurakani.text.Entry
import kotlinx.coroutines.launch

@Composable
fun DictionaryPage(app: KurakaniApp, modifier: Modifier, onBack: () -> Unit) {
    val settings by app.settings.all.collectAsStateWithLifecycle()
    val entries = settings.dictionary
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var search by rememberSaveable { mutableStateOf("") }
    // Which entry is being edited, or a blank one for a new one.
    var editing by remember { mutableStateOf<Entry?>(null) }
    // Rows that come back after "Undo" are new ones, and not the ones that were swiped away.
    var round by remember { mutableIntStateOf(0) }

    fun change(edit: (List<Entry>) -> List<Entry>) = app.settings.change { it.copy(dictionary = edit(it.dictionary)) }

    fun delete(entry: Entry) {
        val at = app.settings.now.dictionary.indexOf(entry)
        if (at < 0) return
        change { it - entry }
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            val answer = snackbar.showSnackbar("\"${entry.right}\" deleted", "Undo", duration = SnackbarDuration.Short)
            if (answer == SnackbarResult.ActionPerformed) {
                round++
                change { if (entry in it) it else it.take(at) + entry + it.drop(at) }
            }
        }
    }

    BackHandler(onBack = onBack)
    DictionaryScreen(
        entries, search, modifier, snackbar, round, onSearch = { search = it }, onBack = onBack,
        onAdd = { editing = Entry("", "") }, onEdit = { editing = it }, onDelete = ::delete,
    )
    editing?.let { old ->
        val isNew = old.wrong.isEmpty()
        Sheet(if (isNew) "Add a word" else "Edit word", { editing = null }) {
            EntrySheetContent(
                old, entries - old,
                onDelete = {
                    editing = null
                    delete(old)
                },
            ) { new ->
                change { all -> if (old in all) all.map { if (it == old) new else it } else all + new }
                editing = null
            }
        }
    }
}

@Composable
fun DictionaryScreen(
    entries: List<Entry>, search: String, modifier: Modifier = Modifier, snackbar: SnackbarHostState = SnackbarHostState(),
    round: Int = 0, onSearch: (String) -> Unit = {}, onBack: () -> Unit = {}, onAdd: () -> Unit = {},
    onEdit: (Entry) -> Unit = {}, onDelete: (Entry) -> Unit = {},
) {
    val shown = entries.distinct().filter { search.trim().lowercase() in "${it.right}\n${it.wrong}".lowercase() }
    Box(modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(SPACE)) {
            Row(Modifier.padding(start = 4.dp, end = SPACE, top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onBack) { Icon(painterResource(R.drawable.ic_back), contentDescription = "Back") }
                PageTitle("Dictionary", Modifier.padding(start = 4.dp), top = 0)
            }
            if (entries.isNotEmpty()) SearchField(search, onSearch)
            if (shown.isEmpty()) {
                Dim(
                    if (entries.isEmpty()) "Is a name or a word often written wrong? Add it here, and Kurakani writes it your way."
                    else "No word matches \"${search.trim()}\".",
                    Modifier.padding(horizontal = SPACE * 2),
                )
            } else {
                Dim("Swipe a word to the left to delete it.", Modifier.padding(horizontal = SPACE * 2))
                // The space at the end is for the button that covers it.
                LazyColumn(
                    Modifier.weight(1f), contentPadding = PaddingValues(start = SPACE, end = SPACE, bottom = 96.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(shown, key = { "$round\n${it.wrong}\n${it.right}" }) { entry ->
                        EntryRow(entry, Modifier.animateItem(), { onEdit(entry) }, { onDelete(entry) })
                    }
                }
            }
        }
        Column(
            Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(SPACE),
            horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            SnackbarHost(snackbar)
            MainButton("Add a word", Modifier.heightIn(min = 56.dp), onClick = onAdd)
        }
    }
}

@Composable
private fun SearchField(search: String, onSearch: (String) -> Unit) {
    OutlinedTextField(
        search, onSearch, Modifier.fillMaxWidth().padding(horizontal = SPACE), singleLine = true, shape = CircleShape,
        placeholder = { Text("Search") },
        leadingIcon = { SmallIcon(R.drawable.ic_search, MaterialTheme.colorScheme.onSurfaceVariant) },
        trailingIcon = if (search.isEmpty()) null else ({
            IconButton({ onSearch("") }) { Icon(painterResource(R.drawable.ic_close), contentDescription = "Clear the search") }
        }),
        colors = OutlinedTextFieldDefaults.colors(
            focusedContainerColor = MaterialTheme.colorScheme.surfaceContainerLow,
            unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainerLow,
            unfocusedBorderColor = MaterialTheme.colorScheme.outlineVariant,
        ),
    )
}

@Composable
private fun EntryRow(entry: Entry, modifier: Modifier, onEdit: () -> Unit, onDelete: () -> Unit) {
    SwipeToDismissBox(
        rememberSwipeToDismissBoxState(),
        backgroundContent = {
            Row(
                Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surfaceContainerHighest, MaterialTheme.shapes.medium)
                    .padding(horizontal = SPACE),
                Arrangement.spacedBy(8.dp, Alignment.End), Alignment.CenterVertically,
            ) {
                Text("Delete", style = MaterialTheme.typography.labelLarge)
                SmallIcon(R.drawable.ic_delete, MaterialTheme.colorScheme.onSurface)
            }
        },
        modifier = modifier, enableDismissFromStartToEnd = false, onDismiss = { onDelete() },
    ) {
        Surface(shape = MaterialTheme.shapes.medium, color = MaterialTheme.colorScheme.surfaceContainerLow) {
            SettingRow(
                entry.right, "instead of ${entry.wrong}", onClick = onEdit,
                // For those who cannot swipe.
                modifier = Modifier.semantics {
                    customActions = listOf(CustomAccessibilityAction("Delete") { onDelete(); true })
                },
            ) { Arrow() }
        }
    }
}

@Composable
fun EntrySheetContent(old: Entry, others: List<Entry>, onDelete: () -> Unit = {}, onSave: (Entry) -> Unit = {}) {
    var wrong by remember { mutableStateOf(old.wrong) }
    var right by remember { mutableStateOf(old.right) }
    var problem by remember { mutableStateOf<String?>(null) }
    Column(verticalArrangement = Arrangement.spacedBy(SPACE)) {
        OutlinedTextField(
            wrong, { wrong = it }, Modifier.fillMaxWidth(), label = { Text("When Kurakani writes") }, singleLine = true,
        )
        OutlinedTextField(
            right, { right = it }, Modifier.fillMaxWidth(), label = { Text("It should be") }, singleLine = true,
        )
        problem?.let { Result(it, false) }
        MainButton("Save", Modifier.fillMaxWidth()) {
            val new = Entry(wrong.trim(), right.trim())
            val same = others.firstOrNull { Dictionary.keyOf(it.wrong) == Dictionary.keyOf(new.wrong) }
            problem = when {
                new.wrong.isEmpty() || new.right.isEmpty() -> "Please fill in both fields."
                Dictionary.problemWith(new) != null -> "The first field needs at least one letter or number."
                same != null -> "\"${same.wrong}\" is already in the dictionary."
                else -> null
            }
            if (problem == null) onSave(new)
        }
        if (old.wrong.isNotEmpty()) {
            TextButton(onDelete, Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Text("Delete this word") }
        }
    }
}
