package cn.campus.activity;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static cn.campus.activity.Timeline.Kind.*;
import static org.junit.Assert.assertEquals;

public class TimelineTest {
    private final List<String> spans = new ArrayList<>();
    private final Timeline.Sink sink = (pkg, title, start, end) ->
            spans.add(start + "-" + end + " " + pkg + "/" + title);

    @Test public void screenAndAppIntervalsCoverTimeExactlyOnce() {
        Timeline t = new Timeline(sink, 10, true, true, "a", "Reader", "");
        t.accept(11, RESUME, "a", "Reader");
        t.accept(20, RESUME, "b", "Notes");
        t.accept(22, PAUSE, "a", "Reader");
        t.accept(30, PAUSE, "b", "Notes");
        t.accept(35, SCREEN_OFF, "", "");
        t.flush(40);
        assertEquals(Arrays.asList("10-20 a/Reader", "20-30 b/Notes", "30-35 /亮屏 · 前台应用未识别"), spans);
    }

    @Test public void lockAndPowerEventsCutUseUntilInteractiveAndUnlockedAgain() {
        Timeline t = new Timeline(sink, 10, true, true, "a", "Reader", "");
        t.accept(20, LOCK, "", "");
        t.accept(21, SCREEN_OFF, "", "");
        t.accept(42, SCREEN_ON, "", "");
        t.accept(44, UNLOCK, "", "");
        t.flush(60);
        assertEquals(Arrays.asList("10-20 a/Reader", "44-60 a/Reader"), spans);
    }

    @Test public void titlesOnlyApplyToCurrentActivityAndSurviveAProcessRestart() {
        Timeline t = new Timeline(sink, 10, true, true, "a", "Reader", "");
        t.accept(12, TITLE, "b", "Wrong app");
        t.accept(20, TITLE, "a", "Chapter 1");
        t.accept(22, TITLE, "a", "Chapter 1");
        t.flush(25);
        t = new Timeline(sink, t.cursor, t.interactive, t.unlocked, t.app, t.activity, t.title);
        t.accept(24, RESUME, "b", "Late event");
        t.accept(30, RESUME, "a", "Library");
        t.accept(32, PAUSE, "a", "Reader");
        t.flush(34);
        assertEquals(Arrays.asList("10-20 a/Reader", "20-25 a/Chapter 1", "25-30 a/Chapter 1",
                "30-34 a/Library"), spans);
    }

    @Test public void unexpectedRestartDoesNotAttributeThePoweredOffGap() {
        Timeline t = new Timeline(sink, 10, true, true, "a", "Reader", "");
        t.accept(100, BOOT, "", "");
        t.accept(110, SCREEN_ON, "", "");
        t.accept(114, RESUME, "b", "Notes");
        t.accept(120, UNLOCK, "", "");
        t.accept(130, SHUTDOWN, "", "");
        t.flush(900);
        assertEquals(Arrays.asList("120-130 b/Notes"), spans);
    }
}
