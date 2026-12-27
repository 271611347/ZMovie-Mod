package com.github.tvbox.osc.util;

import com.github.tvbox.osc.bean.Movie;
import com.github.tvbox.osc.bean.MovieSort;

import java.util.ArrayList;
import java.util.Calendar;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;

/**
 * 影视仓式通用筛选：任何点播源都补充年份 / 地区 / 类型三项条件，
 * 即使源本身不提供筛选项，也能在已加载（或全量扫描）的影片上过滤。
 */
public final class ClientFilter {
    public static final String KEY_AREA = "client_area";
    public static final String KEY_TYPE = "client_type";
    public static final String KEY_YEAR = "client_year";

    private ClientFilter() {
    }

    private static MovieSort.SortFilter make(String key, String name, String[] labels) {
        MovieSort.SortFilter filter = new MovieSort.SortFilter();
        filter.key = key;
        filter.name = name;
        filter.values = new LinkedHashMap<>();
        for (String label : labels) {
            filter.values.put(label, "全部".equals(label) ? "" : label);
        }
        return filter;
    }

    public static ArrayList<MovieSort.SortFilter> create() {
        ArrayList<MovieSort.SortFilter> filters = new ArrayList<>();
        int year = Calendar.getInstance().get(Calendar.YEAR);
        ArrayList<String> years = new ArrayList<>();
        years.add("全部");
        for (int y = year; y >= 2010; y--) {
            years.add(String.valueOf(y));
        }
        years.add("更早");
        filters.add(make(KEY_YEAR, "年份", years.toArray(new String[0])));
        filters.add(make(KEY_AREA, "地区", new String[]{
                "全部", "大陆", "香港", "台湾", "美国", "韩国", "日本", "泰国",
                "英国", "法国", "德国", "印度", "俄罗斯", "加拿大", "澳大利亚"
        }));
        filters.add(make(KEY_TYPE, "类型", new String[]{
                "全部", "动作", "喜剧", "爱情", "科幻", "恐怖", "剧情", "动画",
                "悬疑", "犯罪", "战争", "奇幻", "冒险", "武侠", "古装", "纪录片", "综艺", "短剧"
        }));
        return filters;
    }

    public static void ensure(ArrayList<MovieSort.SortFilter> filters) {
        if (filters == null) return;
        HashSet<String> keys = new HashSet<>();
        for (MovieSort.SortFilter filter : filters) {
            if (filter != null && filter.key != null) keys.add(filter.key);
        }
        for (MovieSort.SortFilter generic : create()) {
            if (!keys.contains(generic.key)) filters.add(generic);
        }
    }

    public static boolean hasSelection(HashMap<String, String> selection) {
        if (selection == null) return false;
        for (String value : selection.values()) {
            if (notEmpty(value)) return true;
        }
        return false;
    }

    public static boolean active(HashMap<String, String> selection) {
        if (selection == null) return false;
        return notEmpty(selection.get(KEY_YEAR))
                || notEmpty(selection.get(KEY_AREA))
                || notEmpty(selection.get(KEY_TYPE));
    }

    private static boolean notEmpty(String value) {
        return value != null && value.length() > 0;
    }

    public static List<Movie.Video> apply(List<Movie.Video> source, HashMap<String, String> selection) {
        if (source == null) return new ArrayList<>();
        if (!active(selection)) return source;
        ArrayList<Movie.Video> result = new ArrayList<>();
        for (Movie.Video video : source) {
            if (matches(video, selection)) result.add(video);
        }
        return result;
    }

    private static boolean matches(Movie.Video video, HashMap<String, String> selection) {
        if (video == null) return false;
        String year = selection.get(KEY_YEAR);
        if (notEmpty(year)) {
            if ("更早".equals(year)) {
                if (video.year <= 0 || video.year >= 2010) return false;
            } else {
                try {
                    if (video.year != Integer.parseInt(year)) return false;
                } catch (NumberFormatException e) {
                    return false;
                }
            }
        }
        String area = selection.get(KEY_AREA);
        if (notEmpty(area)) {
            String value = video.area;
            if (value == null || value.length() == 0) return false;
            if ("大陆".equals(area)) {
                if (!value.contains("大陆") && !value.contains("中国") && !value.contains("内地")) {
                    return false;
                }
            } else if (!value.contains(area)) {
                return false;
            }
        }
        String type = selection.get(KEY_TYPE);
        if (notEmpty(type)) {
            if (video.type == null || !video.type.contains(type)) return false;
        }
        return true;
    }
}
