    // ===== 客户端筛选：题材映射成源站分类 id + 服务端 year/area + 全量窗口本地过滤 =====
    private static final int FILTER_CMS_PAGE_SIZE = 100;
    private static final int FILTER_CMS_WINDOW = 8;
    private static final int FILTER_SPIDER_WINDOW = 3;
    private static final java.util.concurrent.ConcurrentHashMap<String, ArrayList<String[]>> CMS_CLASS_CACHE =
            new java.util.concurrent.ConcurrentHashMap<>();
    private static final java.util.concurrent.ConcurrentHashMap<String, Integer> CMS_PLAIN_PAGECOUNT =
            new java.util.concurrent.ConcurrentHashMap<>();
    private static final java.util.concurrent.ConcurrentHashMap<String, Boolean> CMS_DIM_HONORED =
            new java.util.concurrent.ConcurrentHashMap<>();

    private okhttp3.OkHttpClient newFilterHttpClient() {
        okhttp3.Dispatcher dispatcher = new okhttp3.Dispatcher();
        dispatcher.setMaxRequests(24);
        dispatcher.setMaxRequestsPerHost(10);
        return OkGo.getInstance().getOkHttpClient().newBuilder()
                .dispatcher(dispatcher)
                .connectTimeout(12, TimeUnit.SECONDS)
                .readTimeout(20, TimeUnit.SECONDS)
                .build();
    }

    /** 缓存源站 ac=list 的 class 目录：{type_id, type_name}。 */
    private ArrayList<String[]> cmsClasses(okhttp3.OkHttpClient client, okhttp3.HttpUrl base, int type, String sourceKey) {
        String cacheKey = sourceKey + "|" + base.host() + base.encodedPath();
        ArrayList<String[]> cached = CMS_CLASS_CACHE.get(cacheKey);
        if (cached != null) return cached;
        try {
            okhttp3.HttpUrl url = base.newBuilder().setQueryParameter("ac", "list").build();
            okhttp3.Request request = new okhttp3.Request.Builder().url(url).build();
            try (okhttp3.Response response = client.newCall(request).execute()) {
                if (!response.isSuccessful()) return new ArrayList<>();
                okhttp3.ResponseBody body = response.body();
                if (body == null) return new ArrayList<>();
                String text = body.string();
                if (text == null || text.isEmpty()) return new ArrayList<>();
                ArrayList<String[]> out = new ArrayList<>();
                if (type == 0) {
                    java.util.regex.Matcher m = java.util.regex.Pattern
                            .compile("<ty\\s+id=\"([^\"]+)\"[^>]*>([^<]+)</ty>")
                            .matcher(text);
                    while (m.find()) out.add(new String[]{m.group(1).trim(), m.group(2).trim()});
                } else {
                    JsonObject obj = JsonParser.parseString(text).getAsJsonObject();
                    JsonElement cls = obj.has("class") ? obj.get("class") : obj.get("classes");
                    if (cls != null && cls.isJsonArray()) {
                        for (JsonElement ele : cls.getAsJsonArray()) {
                            JsonObject c = ele.getAsJsonObject();
                            JsonElement idEl = c.has("type_id") ? c.get("type_id") : c.get("id");
                            JsonElement nameEl = c.has("type_name") ? c.get("type_name") : c.get("name");
                            if (idEl != null && nameEl != null) {
                                out.add(new String[]{idEl.getAsString().trim(), nameEl.getAsString().trim()});
                            }
                        }
                    }
                }
                if (!out.isEmpty()) CMS_CLASS_CACHE.put(cacheKey, out);
                return out;
            }
        } catch (Throwable th) {
            L.w("cmsClasses " + sourceKey + " err=" + th.getMessage());
            return new ArrayList<>();
        }
    }

    /**
     * 把「类型：动作」映射到源站自己的题材分类 id（动作片 → type_id）。
     * 实测 maccms 上 t=电影 + class=动作 会返回 0 条，而直接 t=动作片 + year=2026 才命中完整片库。
     */
    private static String resolveGenreId(ArrayList<String[]> classes, String want) {
        if (classes == null || classes.isEmpty() || want == null || want.length() == 0) return null;
        String[] suffixes = {"片", "剧", ""};
        for (String suffix : suffixes) {
            String candidate = want + suffix;
            for (String[] item : classes) {
                if (candidate.equals(item[1])) return item[0];
            }
        }
        for (String[] item : classes) {
            if (item[1].contains(want)) return item[0];
        }
        if ("动画".equals(want) || "动漫".equals(want)) {
            for (String[] item : classes) if (item[1].contains("动漫")) return item[0];
        }
        return null;
    }

    private static boolean isMovieSortName(String sortName) {
        if (sortName == null) return false;
        return sortName.contains("电影") || sortName.contains("影片");
    }

    private okhttp3.HttpUrl buildCmsListUrl(okhttp3.HttpUrl base, int type, String categoryId,
                                            int page, HashMap<String, String> cmsParams) {
        okhttp3.HttpUrl.Builder builder = base.newBuilder()
                .setQueryParameter("ac", type == 0 ? "videolist" : "detail")
                .setQueryParameter("t", categoryId == null ? "" : categoryId)
                .setQueryParameter("pg", String.valueOf(Math.max(1, page)))
                .setQueryParameter("pagesize", String.valueOf(FILTER_CMS_PAGE_SIZE));
        if (cmsParams != null) {
            for (java.util.Map.Entry<String, String> entry : cmsParams.entrySet()) {
                String key = entry.getKey();
                String value = entry.getValue();
                if (key == null || key.length() == 0 || value == null || value.length() == 0) continue;
                builder.addQueryParameter(key, value);
            }
        }
        return builder.build();
    }

    private AbsXml fetchCmsPage(okhttp3.OkHttpClient client, okhttp3.HttpUrl url, int type, String sourceKey) {
        try {
            okhttp3.Request request = new okhttp3.Request.Builder().url(url).build();
            try (okhttp3.Response response = client.newCall(request).execute()) {
                if (!response.isSuccessful()) return null;
                okhttp3.ResponseBody body = response.body();
                if (body == null) return null;
                String text = body.string();
                if (text == null || text.isEmpty()) return null;
                return type == 0 ? parseXml(null, text, sourceKey, 0) : parseJson(null, text, sourceKey, 0);
            }
        } catch (Throwable th) {
            return null;
        }
    }

    /**
     * 逐维度探测源站是否真的按参数过滤：对比「只带该参数」与「不带参数」的 pagecount，
     * 严格变少才算认。结果按 源+分类+参数值 缓存。
     */
    private boolean cmsDimHonored(okhttp3.OkHttpClient client, okhttp3.HttpUrl base, int type,
                                  String categoryId, String sourceKey, String param, String value) {
        String plainKey = sourceKey + "|" + type + "|" + categoryId;
        Integer plainCount = CMS_PLAIN_PAGECOUNT.get(plainKey);
        if (plainCount == null) {
            AbsXml plain = fetchCmsPage(client,
                    buildCmsListUrl(base, type, categoryId, 1, null), type, sourceKey);
            plainCount = plain != null && plain.movie != null ? Math.max(1, plain.movie.pagecount) : -1;
            CMS_PLAIN_PAGECOUNT.put(plainKey, plainCount);
        }
        if (plainCount <= 0) return false;
        String dimKey = plainKey + "|" + param + "=" + value;
        Boolean cached = CMS_DIM_HONORED.get(dimKey);
        if (cached != null) return cached;
        HashMap<String, String> one = new HashMap<>();
        one.put(param, value);
        AbsXml probed = fetchCmsPage(client,
                buildCmsListUrl(base, type, categoryId, 1, one), type, sourceKey);
        boolean honored = probed != null && probed.movie != null
                && probed.movie.pagecount > 0 && probed.movie.pagecount < plainCount;
        CMS_DIM_HONORED.put(dimKey, honored);
        return honored;
    }

    /** spider 源没法用 pagecount 对比，沿用首页探测：任意一条命中即认为源已处理。 */
    private static HashMap<String, String> clientOnlyDims(HashMap<String, String> selection,
                                                          List<Movie.Video> probe, boolean probeHasData,
                                                          boolean genreRedirected) {
        HashMap<String, String> out = new HashMap<>();
        if (selection == null) return out;
        for (String key : new String[]{ClientFilter.KEY_YEAR, ClientFilter.KEY_AREA, ClientFilter.KEY_TYPE}) {
            String want = selection.get(key);
            if (!ClientFilter.notEmpty(want)) continue;
            if (ClientFilter.KEY_TYPE.equals(key) && genreRedirected) continue;
            if (!probeHasData || probe == null) {
                out.put(key, want);
                continue;
            }
            boolean honored = false;
            for (Movie.Video video : probe) {
                if (video == null) continue;
                if (Boolean.TRUE.equals(ClientFilter.matchDim(video, key, want))) {
                    honored = true;
                    break;
                }
            }
            if (!honored) out.put(key, want);
        }
        return out;
    }

    /** totalPages 是折算后的 UI 页数：本地过滤一页 UI 会取源站 FILTER_CMS_WINDOW 页。 */
    private static AbsXml buildFilteredResult(ArrayList<Movie.Video> matches, int totalPages) {
        AbsXml out = new AbsXml();
        Movie movie = new Movie();
        movie.videoList = new ArrayList<>(matches);
        movie.page = 1;
        movie.pagecount = Math.max(1, totalPages);
        out.movie = movie;
        return out;
    }

    private static void collectFiltered(List<Movie.Video> source, HashMap<String, String> clientOnly,
                                        HashSet<String> seen, ArrayList<Movie.Video> out) {
        if (source == null) return;
        List<Movie.Video> filtered = ClientFilter.apply(source, clientOnly);
        for (Movie.Video video : filtered) {
            if (video == null) continue;
            String key = (video.id == null ? "" : video.id) + "|" + (video.name == null ? "" : video.name);
            if (!seen.add("I|" + key)) continue;
            // 同名同海报的重复条目（源站同片多 id）只保留一条
            String np = (video.name == null ? "" : video.name) + "|" + (video.pic == null ? "" : video.pic);
            if (!np.equals("|") && !seen.add("N|" + np)) continue;
            out.add(video);
        }
    }

    /**
     * 并发取源站 [from, to] 页并按 clientOnly 过滤。
     * 一页 UI 对应 8 个源站页，保证源站全部分页都能被覆盖，不设页数/命中数上限。
     */
    private void fetchCmsWindow(okhttp3.OkHttpClient client, okhttp3.HttpUrl base, int type,
                                String categoryId, String sourceKey, HashMap<String, String> cmsParams,
                                HashMap<String, String> clientOnly, int from, int to,
                                HashSet<String> seen, ArrayList<Movie.Video> matches) {
        int count = Math.max(0, to - from + 1);
        if (count == 0) return;
        final AbsXml[] pages = new AbsXml[count];
        for (int p = from; p <= to; p++) {
            final int index = p - from;
            final okhttp3.HttpUrl url = buildCmsListUrl(base, type, categoryId, p, cmsParams);
            final int pageType = type;
            client.newCall(new okhttp3.Request.Builder().url(url).build()).enqueue(new okhttp3.Callback() {
                @Override
                public void onFailure(okhttp3.Call call, java.io.IOException e) {
                }

                @Override
                public void onResponse(okhttp3.Call call, okhttp3.Response response) {
                    try {
                        okhttp3.ResponseBody body = response.body();
                        if (body != null) {
                            String text = body.string();
                            if (text != null && !text.isEmpty()) {
                                pages[index] = pageType == 0
                                        ? parseXml(null, text, sourceKey, 0)
                                        : parseJson(null, text, sourceKey, 0);
                            }
                        }
                    } catch (Throwable ignored) {
                    } finally {
                        response.close();
                    }
                }
            });
        }
        long deadline = System.currentTimeMillis() + 25_000L;
        while (System.currentTimeMillis() < deadline) {
            boolean done = true;
            for (AbsXml p : pages) if (p == null) { done = false; break; }
            if (done) break;
            try {
                Thread.sleep(120L);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        // 超时/失败的页同步补抓两轮，保证窗口内一页都不漏
        for (int pass = 0; pass < 2; pass++) {
            boolean missing = false;
            for (int i = 0; i < pages.length; i++) {
                if (pages[i] != null) continue;
                missing = true;
                pages[i] = fetchCmsPage(client, buildCmsListUrl(base, type, categoryId, from + i, cmsParams), type, sourceKey);
            }
            if (!missing) break;
        }
        for (AbsXml pageData : pages) {
            if (pageData != null && pageData.movie != null) {
                collectFiltered(pageData.movie.videoList, clientOnly, seen, matches);
            }
        }
    }

    private void loadCmsFilteredAll(String api, int type, String categoryId, String sourceKey,
                                    HashMap<String, String> filters, int requestId, int page,
                                    String sortName) {
        okhttp3.HttpUrl base = okhttp3.HttpUrl.parse(api);
        if (base == null) {
            postCategoryResult(null, requestId);
            return;
        }
        okhttp3.OkHttpClient client = newFilterHttpClient();
        int startPage = Math.max(1, page);
        try {
            String effectiveCategoryId = categoryId;
            boolean genreRedirected = false;
            if (ClientFilter.notEmpty(filters.get(ClientFilter.KEY_TYPE)) && isMovieSortName(sortName)) {
                ArrayList<String[]> classes = cmsClasses(client, base, type, sourceKey);
                String genreId = resolveGenreId(classes, filters.get(ClientFilter.KEY_TYPE));
                if (genreId != null && !genreId.equals(categoryId)) {
                    effectiveCategoryId = genreId;
                    genreRedirected = true;
                    L.w("filterGenreRedirect " + sourceKey + " " + categoryId + " -> " + genreId
                            + " (" + filters.get(ClientFilter.KEY_TYPE) + ")");
                }
            }
            HashMap<String, String> cmsParams = ClientFilter.cmsParams(filters);
            AbsXml first = fetchCmsPage(client,
                    buildCmsListUrl(base, type, effectiveCategoryId, startPage, cmsParams), type, sourceKey);
            if (first == null || first.movie == null || first.movie.videoList == null || first.movie.videoList.isEmpty()) {
                if (!cmsParams.isEmpty()) {
                    AbsXml plain = fetchCmsPage(client,
                            buildCmsListUrl(base, type, effectiveCategoryId, startPage, null), type, sourceKey);
                    if (plain != null && plain.movie != null && plain.movie.videoList != null && !plain.movie.videoList.isEmpty()) {
                        first = plain;
                        cmsParams = new HashMap<>();
                    }
                }
            }
            if (first == null || first.movie == null || first.movie.videoList == null) {
                postCategoryResult(null, requestId);
                return;
            }

            // 逐维度用 pagecount 对比确认源站是否真的按参数过滤；不认的维度全部转本地过滤
            HashMap<String, String> honoredParams = new HashMap<>();
            for (java.util.Map.Entry<String, String> entry : cmsParams.entrySet()) {
                if (cmsDimHonored(client, base, type, effectiveCategoryId, sourceKey, entry.getKey(), entry.getValue())) {
                    honoredParams.put(entry.getKey(), entry.getValue());
                }
            }
            cmsParams = honoredParams;
            HashMap<String, String> clientOnly = new HashMap<>();
            for (String key : new String[]{ClientFilter.KEY_YEAR, ClientFilter.KEY_AREA, ClientFilter.KEY_TYPE}) {
                String want = filters.get(key);
                if (!ClientFilter.notEmpty(want)) continue;
                if (ClientFilter.KEY_TYPE.equals(key) && genreRedirected) continue;
                String param = ClientFilter.cmsParam(key);
                if (param != null && honoredParams.containsKey(param)) continue;
                clientOnly.put(key, want);
            }
            if (clientOnly.isEmpty()) {
                // 源站已经按条件过滤（或没有需要本地补的维度）：直接用源站结果，分页沿用原生 pagecount
                postCategoryResult(first, requestId);
                return;
            }

            int realMaxPage = Math.max(1, first.movie.pagecount);
            int uiMaxPage = (realMaxPage + FILTER_CMS_WINDOW - 1) / FILTER_CMS_WINDOW;
            int from = (startPage - 1) * FILTER_CMS_WINDOW + 1;
            int to = Math.min(realMaxPage, from + FILTER_CMS_WINDOW - 1);
            ArrayList<Movie.Video> matches = new ArrayList<>();
            HashSet<String> seen = new HashSet<>();
            if (from <= to) {
                fetchCmsWindow(client, base, type, effectiveCategoryId, sourceKey, cmsParams,
                        clientOnly, from, to, seen, matches);
            }
            if (requestId == categoryRequestId) {
                L.w("filterWindow " + sourceKey + " pages=" + from + "-" + to + "/" + realMaxPage
                        + " hits=" + matches.size() + " clientOnly=" + clientOnly.keySet());
                postCategoryResult(buildFilteredResult(matches, uiMaxPage), requestId);
            }
        } finally {
            client.dispatcher().executorService().shutdown();
        }
    }

    private void loadSpiderFilteredAll(Spider sp, String categoryId, String sourceKey,
                                       HashMap<String, String> filters, int requestId, int page) {
        if (sp == null) {
            postCategoryResult(null, requestId);
            return;
        }
        HashMap<String, String> spiderFilters = ClientFilter.stripClientKeys(filters);
        int startPage = Math.max(1, page);
        AbsXml first = parseJson(null, sp.categoryContent(categoryId, String.valueOf(startPage), true, spiderFilters), sourceKey, 0);
        if (first == null || first.movie == null || first.movie.videoList == null) {
            postCategoryResult(null, requestId);
            return;
        }
        HashMap<String, String> clientOnly = clientOnlyDims(filters, first.movie.videoList, !first.movie.videoList.isEmpty(), false);
        if (clientOnly.isEmpty()) {
            postCategoryResult(first, requestId);
            return;
        }
        int realMaxPage = Math.max(1, first.movie.pagecount);
        int uiMaxPage = (realMaxPage + FILTER_SPIDER_WINDOW - 1) / FILTER_SPIDER_WINDOW;
        int from = (startPage - 1) * FILTER_SPIDER_WINDOW + 1;
        int to = Math.min(realMaxPage, from + FILTER_SPIDER_WINDOW - 1);
        ArrayList<Movie.Video> matches = new ArrayList<>();
        HashSet<String> seen = new HashSet<>();
        for (int p = from; p <= to; p++) {
            if (requestId != categoryRequestId) return;
            AbsXml item = p == startPage ? first
                    : parseJson(null, sp.categoryContent(categoryId, String.valueOf(p), true, spiderFilters), sourceKey, 0);
            if (item != null && item.movie != null) {
                collectFiltered(item.movie.videoList, clientOnly, seen, matches);
            }
        }
        if (requestId == categoryRequestId) {
            postCategoryResult(buildFilteredResult(matches, uiMaxPage), requestId);
        }
    }

