package com.geopro.mathvision;

import android.content.Intent;
import android.print.PrintManager;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.ActivityCallback;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

@CapacitorPlugin(name = "Exam")
public class ExamPlugin extends Plugin {
    @PluginMethod public void print(PluginCall call) {
        getActivity().runOnUiThread(() -> {
            try {
                PrintManager manager = getActivity().getSystemService(PrintManager.class);
                manager.print("MathVision", getBridge().getWebView().createPrintDocumentAdapter("MathVision"), null);
                call.resolve();
            } catch (Exception e) { call.reject("Không mở được dịch vụ in.", e); }
        });
    }
    @PluginMethod public void save(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        intent.setType("application/json");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.putExtra(Intent.EXTRA_TITLE, "MathVision.json");
        startActivityForResult(call, intent, "onSave");
    }
    @ActivityCallback private void onSave(PluginCall call, ActivityResult result) {
        if (call == null) return;
        Intent data = result.getData();
        if (result.getResultCode() != android.app.Activity.RESULT_OK || data == null || data.getData() == null) {
            call.reject("Đã hủy lưu đề.");
            return;
        }
        try (OutputStream out = getContext().getContentResolver().openOutputStream(data.getData())) {
            out.write(call.getString("text", "").getBytes(StandardCharsets.UTF_8));
        } catch (Exception e) { call.reject("Không ghi được tệp đề.", e); return; }
        call.resolve();
    }
}
