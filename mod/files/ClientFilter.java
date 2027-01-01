package com.github.tvbox.osc.util;

import com.github.tvbox.osc.bean.Movie;
import com.github.tvbox.osc.bean.MovieSort;

import java.util.ArrayList;
import java.util.Calendar;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 通用筛选：年份 / 地区 / 类型。
 *
 * 取数顺序：
 * 1. 类型先映射成源站自己的分类 id（SourceViewModel），年份/地区按 year/area 参数发给源站；
 *    源站认这些参数时直接用源站结果（快、准，分页沿用原生分页）。
 * 2. 源站忽略参数时，由 SourceViewModel 按窗口全量取数，再用本类的本地匹配过滤。
 *
 * 本地匹配语义：年份、地区“有证据才保留”（无字段视为不匹配，保证筛出的都是真命中的）；
 * 类型在只有分类名（国产剧/大陆综艺这类）时判为未知放行，避免整页清空。
 */
public final class ClientFilter {
    public static final String KEY_AREA = "client_area";
    public static final String KEY_TYPE = "client_type";
    public static final String KEY_YEAR = "client_year";

    private static final Pattern YEAR_PATTERN = Pattern.compile("(19\\d{2}|20\\d{2})");
    private static final Pattern SPLIT_PATTERN = Pattern.compile("[\\s/|,，、;；·]+");

    /** 地区别名组：第一项是界面上的取值，其余是源数据里可能出现的写法（含英文）。
     *  香港/台湾/澳门排在大陆前面，保证「中国台湾」这类写法先归到具体地区。 */
    private static final String[][] AREA_ALIASES = {
            {"香港", "香港", "港", "粤语", "广东话", "hongkong", "hk"},
            {"台湾", "台湾", "台", "闽南语", "台语", "taiwan"},
            {"大陆", "大陆", "中国大陆", "中国", "内地", "国产", "国语", "普通话", "汉语", "中文", "华语", "china", "mainland"},
            {"美国", "美国", "美", "英语", "英文", "usa", "united states", "america"},
            {"韩国", "韩国", "韩", "韩语", "韩文", "korea"},
            {"日本", "日本", "日", "日语", "日文", "japan"},
            {"泰国", "泰国", "泰", "泰语", "thailand"},
            {"英国", "英国", "英", "英剧", "uk", "britain"},
            {"法国", "法国", "法", "法语", "france"},
            {"德国", "德国", "德", "德语", "germany"},
            {"印度", "印度", "印", "印地语", "india"},
            {"俄罗斯", "俄罗斯", "俄", "俄语", "russia"},
            {"加拿大", "加拿大", "加", "canada"},
            {"澳大利亚", "澳大利亚", "澳洲", "澳", "australia"},
    };

    /** 这些写法不属于大陆，选「大陆」时要排除。 */
    private static final String[] NOT_MAINLAND = {"台湾", "香港", "澳门"};

    /** 类型别名组：第一项是界面上的取值（含英文写法，匹配时统一转小写）。 */
    private static final String[][] TYPE_ALIASES = {
            {"动作", "动作", "武打", "功夫", "武侠", "action"},
            {"喜剧", "喜剧", "搞笑", "幽默", "comedy"},
            {"爱情", "爱情", "言情", "恋爱", "romance", "love"},
            {"科幻", "科幻", "未来", "sci-fi", "scifi", "science fiction"},
            {"恐怖", "恐怖", "惊悚", "鬼片", "灵异", "horror", "thriller"},
            {"剧情", "剧情", "文艺", "家庭", "drama"},
            {"动画", "动画", "动漫", "番剧", "国漫", "日漫", "animation", "anime", "cartoon"},
            {"悬疑", "悬疑", "推理", "悬念", "mystery", "suspense"},
            {"犯罪", "犯罪", "罪案", "警匪", "crime"},
            {"战争", "战争", "军事", "历史", "war"},
            {"奇幻", "奇幻", "魔幻", "玄幻", "fantasy"},
            {"冒险", "冒险", "探险", "adventure"},
            {"武侠", "武侠", "功夫", "古装武侠", "wuxia", "kungfu"},
            {"古装", "古装", "古代", "宫廷", "costume"},
            {"纪录片", "纪录片", "纪录", "纪实", "documentary"},
            {"综艺", "综艺", "真人秀", "脱口秀", "晚会", "variety", "talk show"},
            {"短剧", "短剧", "微短剧", "爽剧", "short drama"},
            {"音乐", "音乐", "歌舞", "唱作", "music"},
    };

    /**
     * 这些 type 值只是“分类名”，不含题材信息。只有它们时可判断不出类型，
     * 不能据此把条目判成“不符合”。
     */
    private static final HashSet<String> CATEGORY_ONLY_TYPES = new HashSet<>();

    static {
        String[] categoryOnly = {
                "电影", "电视剧", "连续剧", "剧集", "剧场", "综艺", "娱乐", "真人秀",
                "动漫", "动画", "番剧", "纪录片", "记录片", "纪录", "纪实",
                "国产剧", "内地剧", "大陆剧", "香港剧", "港剧", "台湾剧", "台剧",
                "日本剧", "日剧", "韩国剧", "韩剧", "欧美剧", "海外剧", "泰国剧",
                "国产动漫", "大陆动漫", "日韩动漫", "欧美动漫", "港台动漫", "日本动漫",
                "大陆综艺", "港台综艺", "日韩综艺", "欧美综艺", "海外综艺",
                "电影解说", "影视解说"
        };
        for (String item : categoryOnly) CATEGORY_ONLY_TYPES.add(item);
    }

    private ClientFilter() {
    }

    // ------------------------------------------------------------------ 筛选项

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

    /** 给任意分类补齐三项通用筛选（源自带同 key 的不重复加）。 */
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

    // ------------------------------------------------------------------ 选中状态

    public static boolean notEmpty(String value) {
        return value != null && value.length() > 0;
    }

    public static boolean hasSelection(HashMap<String, String> selection) {
        if (selection == null) return false;
        for (String value : selection.values()) {
            if (notEmpty(value)) return true;
        }
        return false;
    }

    /** 是否有客户端三项条件被选中（只选了源自带条件的场景不算）。 */
    public static boolean active(HashMap<String, String> selection) {
        if (selection == null) return false;
        return notEmpty(selection.get(KEY_YEAR))
                || notEmpty(selection.get(KEY_AREA))
                || notEmpty(selection.get(KEY_TYPE));
    }

    public static boolean isClientKey(String key) {
        return KEY_YEAR.equals(key) || KEY_AREA.equals(key) || KEY_TYPE.equals(key);
    }

    /** 客户端条件 → CMS 查询参数名（只发 area）。
     *  类型不走 class 参数：实测 t + class 组合会让源站返回 0 条，题材改由 SourceViewModel 映射成分类 id（t）。
     *  年份不发源站：实测 maccms 的 year 过滤会漏掉 vod_year 为空但片名带年份的条目，且「更早」会被当非法值返回垃圾；
     *  年份统一在题材分类内按窗口全量本地过滤（严格匹配）。 */
    public static String cmsParam(String key) {
        if (KEY_AREA.equals(key)) return "area";
        return null;
    }

    /** 把选中的条件整理成要发给 CMS 的查询参数：客户端条件映射成标准参数名，源自带条件原样带走。 */
    public static HashMap<String, String> cmsParams(HashMap<String, String> selection) {
        HashMap<String, String> params = new HashMap<>();
        if (selection == null) return params;
        for (Map.Entry<String, String> entry : selection.entrySet()) {
            String key = entry.getKey();
            String value = entry.getValue();
            if (key == null || !notEmpty(value)) continue;
            String param = isClientKey(key) ? cmsParam(key) : key;
            if (param != null && param.length() > 0) params.put(param, value);
        }
        return params;
    }

    /** 只留客户端三项里有值的条件。 */
    public static HashMap<String, String> clientOnly(HashMap<String, String> selection) {
        HashMap<String, String> out = new HashMap<>();
        if (selection == null) return out;
        for (String key : new String[]{KEY_YEAR, KEY_AREA, KEY_TYPE}) {
            String value = selection.get(key);
            if (notEmpty(value)) out.put(key, value);
        }
        return out;
    }

    /** 去掉客户端私有的 client_* 键，只把源自己认得条件的交给 spider。 */
    public static HashMap<String, String> stripClientKeys(HashMap<String, String> selection) {
        HashMap<String, String> out = new HashMap<>();
        if (selection == null) return out;
        for (Map.Entry<String, String> entry : selection.entrySet()) {
            if (entry.getKey() == null || isClientKey(entry.getKey())) continue;
            if (notEmpty(entry.getValue())) out.put(entry.getKey(), entry.getValue());
        }
        return out;
    }

    // ------------------------------------------------------------------ 匹配

    public static List<Movie.Video> apply(List<Movie.Video> source, HashMap<String, String> selection) {
        if (source == null) return new ArrayList<>();
        if (!active(selection)) return source;
        ArrayList<Movie.Video> result = new ArrayList<>();
        for (Movie.Video video : source) {
            if (matches(video, selection)) result.add(video);
        }
        return result;
    }

    /** 本地过滤：任一维度“明确冲突”就丢，元数据缺失放行。 */
    public static boolean matches(Movie.Video video, HashMap<String, String> selection) {
        if (video == null) return false;
        if (selection == null) return true;
        if (Boolean.FALSE.equals(matchDim(video, KEY_YEAR, selection.get(KEY_YEAR)))) return false;
        if (Boolean.FALSE.equals(matchDim(video, KEY_AREA, selection.get(KEY_AREA)))) return false;
        if (Boolean.FALSE.equals(matchDim(video, KEY_TYPE, selection.get(KEY_TYPE)))) return false;
        return true;
    }

    /**
     * 单维度判定：TRUE 命中 / FALSE 明确不符 / null 元数据不足。
     * 同时用于判断源站是否已经按参数过滤过（首页有任意一条 TRUE 即认为源站认这个参数）。
     */
    public static Boolean matchDim(Movie.Video video, String key, String want) {
        if (video == null || !notEmpty(want)) return null;
        if (KEY_YEAR.equals(key)) return matchYear(video, want);
        if (KEY_AREA.equals(key)) return matchArea(video, want);
        if (KEY_TYPE.equals(key)) return matchType(video, want);
        return null;
    }

    // ------------------------------------------------------------------ 年份

    public static int releaseYear(Movie.Video video) {
        if (video == null) return 0;
        if (video.year > 1900 && video.year <= Calendar.getInstance().get(Calendar.YEAR) + 1) return video.year;
        int parsed = findYear(video.name);
        if (parsed > 0) return parsed;
        return findYear(video.note);
    }

    private static int findYear(String text) {
        if (text == null || text.length() < 4) return 0;
        int max = Calendar.getInstance().get(Calendar.YEAR) + 1;
        Matcher matcher = YEAR_PATTERN.matcher(text);
        while (matcher.find()) {
            int value = Integer.parseInt(matcher.group(1));
            if (value >= 1950 && value <= max) return value;
        }
        return 0;
    }

    private static Boolean matchYear(Movie.Video video, String want) {
        int year = releaseYear(video);
        if (year <= 0) return false;
        if ("更早".equals(want)) return year < 2010;
        try {
            return year == Integer.parseInt(want.trim());
        } catch (NumberFormatException e) {
            return false;
        }
    }

    // ------------------------------------------------------------------ 地区

    public static List<String> areaCandidates(Movie.Video video) {
        ArrayList<String> out = new ArrayList<>();
        if (video == null) return out;
        ArrayList<String> raw = new ArrayList<>();
        addTokens(raw, video.area);
        for (String token : raw) {
            if (isMeaningless(token)) continue;
            if (!out.contains(token)) out.add(token);
        }
        if (!out.isEmpty()) return out;
        for (String token : typeCandidates(video)) addMappedArea(out, token);
        for (String token : splitTokens(video.lang)) addMappedArea(out, token);
        return out;
    }

    /** 源站里常见的占位值，不能当成地区信息。 */
    private static boolean isMeaningless(String token) {
        if (token == null) return true;
        String value = token.trim();
        return value.length() == 0 || "#".equals(value) || "-".equals(value) || "0".equals(value)
                || "null".equalsIgnoreCase(value) || "未知".equals(value) || "其他".equals(value);
    }

    private static void addMappedArea(ArrayList<String> out, String token) {
        if (token == null || token.isEmpty()) return;
        String lower = token.toLowerCase(java.util.Locale.ROOT);
        for (String[] group : AREA_ALIASES) {
            for (int i = 1; i < group.length; i++) {
                if (lower.contains(group[i].toLowerCase(java.util.Locale.ROOT))) {
                    if (!out.contains(group[0])) out.add(group[0]);
                    break;
                }
            }
        }
    }

    private static Boolean matchArea(Movie.Video video, String want) {
        List<String> candidates = areaCandidates(video);
        if (candidates.isEmpty()) return false;
        String[] aliases = aliasesFor(AREA_ALIASES, want);
        for (String candidate : candidates) {
            String lower = candidate.toLowerCase(java.util.Locale.ROOT);
            if ("大陆".equals(want)) {
                boolean excluded = false;
                for (String spot : NOT_MAINLAND) {
                    if (lower.contains(spot)) { excluded = true; break; }
                }
                if (excluded) continue;
            }
            for (String alias : aliases) {
                if (alias.length() > 0 && lower.contains(alias.toLowerCase(java.util.Locale.ROOT))) return true;
            }
        }
        return false;
    }

    // ------------------------------------------------------------------ 类型

    public static List<String> typeCandidates(Movie.Video video) {
        ArrayList<String> out = new ArrayList<>();
        if (video == null) return out;
        addTokens(out, video.type);
        addTokens(out, video.tags);
        return out;
    }

    private static Boolean matchType(Movie.Video video, String want) {
        List<String> tokens = typeCandidates(video);
        if (tokens.isEmpty()) return null;
        boolean hasGenreInfo = false;
        for (String token : tokens) {
            if (!CATEGORY_ONLY_TYPES.contains(token)) {
                hasGenreInfo = true;
                break;
            }
        }
        if (!hasGenreInfo) return null;
        String[] aliases = aliasesFor(TYPE_ALIASES, want);
        for (String token : tokens) {
            String lower = token.toLowerCase(java.util.Locale.ROOT);
            for (String alias : aliases) {
                if (alias.length() > 0 && lower.contains(alias.toLowerCase(java.util.Locale.ROOT))) return true;
            }
        }
        return false;
    }

    // ------------------------------------------------------------------ 工具

    private static String[] aliasesFor(String[][] groups, String want) {
        for (String[] group : groups) {
            if (group[0].equals(want)) return group;
        }
        return new String[]{want};
    }

    private static List<String> splitTokens(String text) {
        ArrayList<String> out = new ArrayList<>();
        addTokens(out, text);
        return out;
    }

    private static void addTokens(List<String> out, String text) {
        if (text == null || text.isEmpty()) return;
        String[] parts = SPLIT_PATTERN.split(text);
        for (String part : parts) {
            if (part == null) continue;
            String token = part.trim();
            if (token.length() == 0) continue;
            if (!out.contains(token)) out.add(token);
        }
    }
}
