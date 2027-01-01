package com.github.tvbox.osc.util;

import com.github.tvbox.osc.bean.Movie;

import org.junit.Test;

import java.util.HashMap;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class ClientFilterTest {

    private static Movie.Video video(String name, int year, String area, String type, String tags) {
        Movie.Video v = new Movie.Video();
        v.name = name;
        v.year = year;
        v.area = area;
        v.type = type;
        v.tags = tags;
        return v;
    }

    private static HashMap<String, String> sel(String year, String area, String type) {
        HashMap<String, String> map = new HashMap<>();
        if (year != null) map.put(ClientFilter.KEY_YEAR, year);
        if (area != null) map.put(ClientFilter.KEY_AREA, area);
        if (type != null) map.put(ClientFilter.KEY_TYPE, type);
        return map;
    }

    @Test
    public void yearFallsBackToNameWhenMissing() {
        Movie.Video v = video("流浪地球2 (2023)", 0, "中国大陆", "科幻片", "科幻,冒险");
        assertEquals(2023, ClientFilter.releaseYear(v));
        assertTrue(ClientFilter.matches(v, sel("2023", null, null)));
        assertFalse(ClientFilter.matches(v, sel("2024", null, null)));
    }

    @Test
    public void areaComesFromAreaField() {
        Movie.Video v = video("流浪地球2", 2023, "中国大陆", "科幻片", "科幻,冒险");
        assertTrue(ClientFilter.matches(v, sel(null, "大陆", null)));
        assertFalse(ClientFilter.matches(v, sel(null, "美国", null)));
    }

    @Test
    public void areaFallsBackToTypeAndLang() {
        Movie.Video hk = video("某剧", 2024, "", "香港剧", null);
        assertTrue(ClientFilter.matches(hk, sel(null, "香港", null)));
        assertFalse(ClientFilter.matches(hk, sel(null, "大陆", null)));

        Movie.Video jp = video("某动漫", 0, "#", "日韩动漫", null);
        jp.area = null;
        jp.lang = "日语";
        assertTrue(ClientFilter.matches(jp, sel(null, "日本", null)));
    }

    @Test
    public void typeUsesVodClassNotOnlyTypeName() {
        Movie.Video series = video("某剧", 2024, "中国大陆", "国产剧", "剧情,爱情,国产剧");
        assertTrue(ClientFilter.matches(series, sel(null, null, "爱情")));
        assertFalse(ClientFilter.matches(series, sel(null, null, "动作")));
    }

    @Test
    public void categoryOnlyTypeIsUnknownAndPasses() {
        Movie.Video series = video("某剧", 2024, "中国大陆", "国产剧", null);
        assertTrue(ClientFilter.matches(series, sel(null, null, "动作")));
    }

    @Test
    public void missingYearOrAreaIsExcluded() {
        Movie.Video pan = video("某某合集", 0, "", "", null);
        assertFalse(ClientFilter.matches(pan, sel("2024", "大陆", "动作")));
        Movie.Video noArea = video("某片", 2024, "", "动作片", "动作");
        assertFalse(ClientFilter.matches(noArea, sel(null, "大陆", null)));
    }

    @Test
    public void englishMetadataAlsoMatches() {
        Movie.Video usa = video("某片", 2024, "USA", "Action", "Action,Sci-Fi");
        assertTrue(ClientFilter.matches(usa, sel("2024", "美国", "动作")));
        Movie.Video jp = video("某片", 2023, "Japan", "Anime", "Action,Adventure");
        assertTrue(ClientFilter.matches(jp, sel("2023", "日本", "动作")));
    }

    @Test
    public void cmsParamsMapClientKeys() {
        HashMap<String, String> params = ClientFilter.cmsParams(sel("2024", "大陆", "动作"));
        assertEquals("2024", params.get("year"));
        assertEquals("大陆", params.get("area"));
        assertFalse(params.containsKey("class"));
    }

    @Test
    public void stripClientKeysKeepsSourceFilters() {
        HashMap<String, String> raw = sel("2024", "大陆", "动作");
        raw.put("class", "6");
        HashMap<String, String> stripped = ClientFilter.stripClientKeys(raw);
        assertEquals("6", stripped.get("class"));
        assertFalse(stripped.containsKey(ClientFilter.KEY_YEAR));
    }
}
