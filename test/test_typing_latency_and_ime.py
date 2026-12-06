#!/usr/bin/env python3
"""Regression tests for hardware-keyboard typing latency and IME composition fixes
across GridCraft, WordCraft, DeckCraft, and PDFCraft."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent


class TestTypingLatencyAndImeFixes(unittest.TestCase):
    def test_activity_templates_diff_ime_deltas_and_reset_composing(self):
        for rel in ("templates/android/SafActivity.java", "templates/android/__CLASS__.java"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            # wakeNativeLoop must return directly after ArtCraftIme.wake() instead of injecting
            # synthetic KEYCODE_UNKNOWN key events on every IME delta.
            wake_start = text.index("private void wakeNativeLoop()")
            wake_body = text[wake_start : wake_start + 350]
            self.assertIn("com.artcraft.ime.ArtCraftIme.wake();\n            return;", wake_body, rel)

            # ObservableEditable.replace must diff by Unicode code-point boundaries and coalesce wakes.
            self.assertIn("Character.codePointAt(oldSeq, prefix)", text, rel)
            self.assertIn("Character.codePointCount(oldSeq, prefix, oldLen)", text, rel)
            self.assertIn("enqueueImeDelta(deleteCodePoints, inserted);", text, rel)

            # Cursor navigation / composition interruption must clear the shadow buffer and restart
            # input without hiding or flashing the soft keyboard.
            self.assertIn("public void imeResetComposing()", text, rel)
            self.assertIn("BaseInputConnection.removeComposingSpans(editable);", text, rel)
            self.assertIn("imm.restartInput(inputView);", text, rel)

            # Hardware keyboards should disable predictive-text suggestions while keeping TYPE_CLASS_TEXT
            # so non-Latin / CJK / Hangul hardware IMEs still work.
            self.assertIn("InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS", text, rel)
            self.assertIn("isHardwareKeyboardActive()", text, rel)
            self.assertIn("if (!implicit || !wasVisible)", text, rel)

    def test_android_activity_caches_key_character_map_and_tracks_ime_wake(self):
        sdk_rs = (ROOT / "vendor" / "android-activity" / "src" / "input" / "sdk.rs").read_text(encoding="utf-8")
        self.assertIn("inner: Arc<KeyCharacterMapInner>", sdk_rs)
        self.assertIn("cache: Mutex<HashMap<(jint, jint), KeyMapChar>>", sdk_rs)
        self.assertNotIn("env.new_global_ref(&self.key_map)", sdk_rs)

        lib_rs = (ROOT / "vendor" / "android-activity" / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertIn("pub fn take_ime_wake_pending() -> bool", lib_rs)
        self.assertIn("pub fn reset_ime_composing(&self)", lib_rs)
        self.assertIn("pub fn reset_ime_composing_if_dirty(&self)", lib_rs)

        native_rs = (
            ROOT / "vendor" / "android-activity" / "src" / "native_activity" / "mod.rs"
        ).read_text(encoding="utf-8")
        self.assertIn("IME_MAY_HAVE_CONTENT.store(true", native_rs)
        self.assertIn("crate::mark_ime_wake_pending();", native_rs)
        self.assertIn('jni::jni_str!("imeResetComposing")', native_rs)
        self.assertIn("guard.clear();", native_rs)

        game_rs = (
            ROOT / "vendor" / "android-activity" / "src" / "game_activity" / "mod.rs"
        ).read_text(encoding="utf-8")
        self.assertIn("pub fn reset_ime_composing(&self)", game_rs)
        self.assertIn("pub fn reset_ime_composing_if_dirty(&self)", game_rs)
        self.assertIn("guard.clear();", game_rs)

    def test_winit_eliminates_double_redraw_and_resets_stale_ime(self):
        winit_rs = (
            ROOT / "vendor" / "winit" / "src" / "platform_impl" / "android" / "mod.rs"
        ).read_text(encoding="utf-8")
        self.assertIn("android_activity::take_ime_wake_pending()", winit_rs)
        self.assertIn("if !ime_wake && !redraw_requested && !has_user_events && !self.pending_redraw", winit_rs)
        self.assertIn("android_app.reset_ime_composing_if_dirty();", winit_rs)
        self.assertIn("self.app.reset_ime_composing();", winit_rs)
        # reset_ime_with_request must no longer toggle set_ime_allowed(false)/(true)
        reset_idx = winit_rs.index("pub fn reset_ime_with_request(")
        reset_body = winit_rs[reset_idx : reset_idx + 220]
        self.assertNotIn("self.set_ime_allowed(false);", reset_body)

    def test_egui_winit_removes_60fps_ime_spin_and_caches_jni(self):
        ew_lib = (ROOT / "vendor" / "egui-winit" / "src" / "lib.rs").read_text(encoding="utf-8")
        take_start = ew_lib.index("pub fn take_egui_input(")
        take_body = ew_lib[take_start : take_start + 3500]
        self.assertNotIn("request_repaint_after(std::time::Duration::from_millis(16))", take_body)
        self.assertIn("crate::ime::android::reset_composing();", ew_lib)
        self.assertIn("crate::safe_area::invalidate_cache();", ew_lib)
        self.assertIn("crate::system_theme::invalidate_cache();", ew_lib)

        ime_rs = (ROOT / "vendor" / "egui-winit" / "src" / "ime.rs").read_text(encoding="utf-8")
        self.assertIn("pub fn reset_composing()", ime_rs)
        self.assertIn('jni_str!("imeResetComposing")', ime_rs)

        safe_rs = (ROOT / "vendor" / "egui-winit" / "src" / "safe_area.rs").read_text(encoding="utf-8")
        self.assertIn("INSET_CACHE", safe_rs)
        self.assertIn("pub fn invalidate_cache()", safe_rs)

        theme_rs = (ROOT / "vendor" / "egui-winit" / "src" / "system_theme.rs").read_text(encoding="utf-8")
        self.assertIn("THEME_CACHE", theme_rs)
        self.assertIn("pub fn invalidate_cache()", theme_rs)

    def test_launcher_and_shared_templates_avoid_per_frame_stalls(self):
        sys_fonts = (ROOT / "templates" / "android" / "system_fonts.rs").read_text(encoding="utf-8")
        self.assertIn("UNAVAILABLE_SCRIPTS", sys_fonts)
        self.assertIn("pub fn ensure_interact_cursor(", sys_fonts)
        self.assertIn("fn refresh_font_links_async()", sys_fonts)

        saf_bridge = (ROOT / "templates" / "android" / "saf_bridge.rs").read_text(encoding="utf-8")
        self.assertIn("if entries.is_empty()", saf_bridge)
        self.assertIn("STAMP_CHECK_INTERVAL", saf_bridge)

        gen = (ROOT / "lib" / "launcher_generator.py").read_text(encoding="utf-8")
        self.assertIn("static LAST_WRITTEN", gen)
        self.assertIn("persist_last_input", gen)
        self.assertIn("typing_active", gen)
        self.assertIn("WordCraft manages its own on-demand font stack", gen)
        self.assertIn("static INTENT_READY", gen)
        self.assertIn("state.pending_rfd.load(Ordering::Acquire) > 0", gen)
        self.assertIn("state.pending_opens.load(Ordering::Acquire) > 0", gen)

    def test_wordcraft_pinned_to_v0191_with_full_android_services(self):
        catalog = (ROOT / "lib" / "catalog.sh").read_text(encoding="utf-8")
        self.assertIn('wordcraft)\n            if [[ "$BUILD_SOURCE" == "stable" ]]; then\n                BUILD_SOURCE="v0.19.1"', catalog)

        gen = (ROOT / "lib" / "launcher_generator.py").read_text(encoding="utf-8")
        self.assertIn("fn saf_file_dialog(", gen)
        self.assertIn("file_dialog: Some(Box::new(", gen)
        self.assertIn("print_native: Some(Box::new(", gen)
        self.assertIn("inner.services.clipboard_html = Some(", gen)
        self.assertIn("@UI@::UiState::from_json(&bytes)", gen)
        self.assertIn("self.inner.open_from_platform(path, None)", gen)


if __name__ == "__main__":
    unittest.main()
