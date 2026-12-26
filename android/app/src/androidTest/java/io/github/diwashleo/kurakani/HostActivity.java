package io.github.diwashleo.kurakani;

import android.app.Activity;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.InputType;
import android.text.SpannableString;
import android.text.style.StyleSpan;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.LinearLayout;

/** Runs as another app. In Java, because the test APK has no Kotlin library of its own. */
public class HostActivity extends Activity {
    private LinearLayout page;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setFitsSystemWindows(true);
        page.setPadding(40, 160, 40, 40);
        int text = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS;
        add("message", "Message", "", text).requestFocus();
        EditText middle = add("middle", "Middle", "Hello world", text);
        middle.setOnFocusChangeListener((view, focused) -> middle.post(() -> middle.setSelection(5)));
        EditText selected = add("selected", "Selected", "one two three", text);
        selected.setOnFocusChangeListener((view, focused) -> selected.post(() -> selected.setSelection(4, 7)));
        EditText bold = add("bold", "Bold", "", text);
        SpannableString formatted = new SpannableString("bold");
        formatted.setSpan(new StyleSpan(Typeface.BOLD), 0, 4, 0);
        bold.setText(formatted);
        bold.setOnFocusChangeListener((view, focused) -> bold.post(() -> bold.setSelection(4)));
        add("password", "Secret", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        add("pin", "Enter your PIN", "", InputType.TYPE_CLASS_NUMBER);
        setContentView(page);
    }

    private EditText add(String name, String hint, String content, int type) {
        EditText field = new EditText(this);
        field.setContentDescription(name);
        field.setHint(hint);
        field.setInputType(type);
        field.setText(content);
        field.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        page.addView(field);
        return field;
    }
}
