package app.n00bgames.ssm;

import android.app.Activity;
import android.app.AlertDialog;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import java.util.function.Consumer;

final class ServerSettings {
    static AlertDialog show(Activity activity, Site current, Site home, boolean profiles, Consumer<Site> switchTo) {
        View form = activity.getLayoutInflater().inflate(R.layout.server_settings, null);
        EditText address = form.findViewById(R.id.address);
        TextView result = form.findViewById(R.id.testResult);
        Button test = form.findViewById(R.id.testServer);
        Button reset = form.findViewById(R.id.resetServer);
        ((TextView) form.findViewById(R.id.defaultServer)).setText(home.origin);
        AlertDialog dialog = new AlertDialog.Builder(activity)
                .setTitle(R.string.server_settings).setView(form)
                .setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(R.string.save_server, null).show();
        Button save = dialog.getButton(AlertDialog.BUTTON_POSITIVE);

        // Bind Save to the exact verified origin. Any edit invalidates the previous test.
        Consumer<Site> allow = candidate -> {
            save.setEnabled(candidate != null && !candidate.origin.equals(current.origin));
            save.setOnClickListener(v -> switchTo.accept(candidate));
        };
        address.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {}
            @Override public void afterTextChanged(Editable s) {
                boolean original = home.origin.contentEquals(s);
                allow.accept(original ? home : null);
                result.setText(current.origin.contentEquals(s) ? R.string.current_server :
                        original ? R.string.reset_ready : R.string.test_first);
            }
        });
        address.setText(current.origin);
        address.setSelectAllOnFocus(true);
        reset.setOnClickListener(v -> {
            address.setText(home.origin);
            address.setSelection(address.length());
        });
        address.setOnEditorActionListener((v, action, event) -> {
            if (action != EditorInfo.IME_ACTION_GO) return false;
            if (test.isEnabled()) test.performClick();
            return true;
        });
        test.setOnClickListener(v -> {
            Site candidate;
            try {
                candidate = new Site(address.getText().toString());
            } catch (IllegalArgumentException invalid) {
                result.setText(R.string.invalid_origin);
                return;
            }
            if (!profiles && !candidate.origin.equals(home.origin)) {
                result.setText(R.string.profiles_required);
                return;
            }
            activity.getSystemService(InputMethodManager.class).hideSoftInputFromWindow(address.getWindowToken(), 0);
            address.setText(candidate.origin);
            address.setEnabled(false);
            test.setEnabled(false);
            reset.setEnabled(false);
            allow.accept(null);
            result.setText(R.string.testing);
            new Thread(() -> {
                String version = null;
                String error = null;
                try {
                    version = ServerCheck.version(candidate);
                } catch (Exception e) {
                    error = ServerCheck.error(activity, e);
                }
                boolean verified = version != null;
                String message = verified ? activity.getString(R.string.tested, version) : error;
                activity.runOnUiThread(() -> {
                    if (!dialog.isShowing() || activity.isDestroyed()) return;
                    address.setEnabled(true);
                    test.setEnabled(true);
                    reset.setEnabled(true);
                    result.setText(message);
                    if (verified || candidate.origin.equals(home.origin)) allow.accept(candidate);
                });
            }, "SSM connection test").start();
        });
        return dialog;
    }
}
