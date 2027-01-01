    // ===== 客户端筛选：先把条件按 CMS 参数发给源站，源站不认再翻页本地过滤 =====
    private static final int FILTER_SCAN_MAX_PAGES = 80;
    private static final int FILTER_SCAN_BATCH = 10;
    private static final int FILTER_CMS_PAGE_SIZE = 100;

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
     * 判断每个选中的客户端维度是不是已经由源站处理过：
     * 拿首页数据探测，任意一条在该维度上命中（matchDim == TRUE）就认为源站认这个参数。
     * 源站没处理的维度才需要本地再过滤。
     */
    private static HashMap<String, String> clientOnlyDims(HashMap<String, String> selection,
                                                          List<Movie.Video> probe, boolean probeHasData) {
        HashMap<String, String> out = new HashMap<>();
        if (selection == null) return out;
        for (String key : new String[]{ClientFilter.KEY_YEAR, ClientFilter.KEY_AREA, ClientFilter.KEY_TYPE}) {
            String want = selection.get(key);
            if (!ClientFilter.notEmpty(want)) continue;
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

    private static AbsXml buildFilteredResult(ArrayList<Movie.Video> matches) {
        AbsXml out = new AbsXml();
        Movie movie = new Movie();
        movie.videoList = new ArrayList<>(matches);
        movie.page = 1;
        movie.pagecount = 1;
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
            if (seen.add(key)) out.add(video);
        }
    }

    private void loadCmsFilteredAll(String api, int type, String categoryId, String sourceKey,
                                    HashMap<String, String> filters, int requestId, int page) {
        okhttp3.HttpUrl base = okhttp3.HttpUrl.parse(api);
        if (base == null) {
            postCategoryResult(null, requestId);
            return;
        }
        okhttp3.OkHttpClient client = newFilterHttpClient();
        HashMap<String, String> cmsParams = ClientFilter.cmsParams(filters);
        int startPage = Math.max(1, page);
        try {
            AbsXml first = fetchCmsPage(client, buildCmsListUrl(base, type, categoryId, startPage, cmsParams), type, sourceKey);
            if (first == null || first.movie == null || first.movie.videoList == null || first.movie.videoList.isEmpty()) {
                // 参数可能被源站当成非法请求直接回空：退回不带筛选参数再取一次，避免误判成“没有内容”
                if (!cmsParams.isEmpty()) {
                    AbsXml plain = fetchCmsPage(client, buildCmsListUrl(base, type, categoryId, startPage, null), type, sourceKey);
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

            HashMap<String, String> clientOnly = clientOnlyDims(filters, first.movie.videoList, !first.movie.videoList.isEmpty());
            if (clientOnly.isEmpty() && !cmsParams.isEmpty()) {
                // 源站已经按参数过滤：直接用源站结果，分页沿用原生 pagecount
                postCategoryResult(first, requestId);
                return;
            }

            ArrayList<Movie.Video> matches = new ArrayList<>();
            HashSet<String> seen = new HashSet<>();
            collectFiltered(first.movie.videoList, clientOnly, seen, matches);
            boolean posted = false;
            int maxPage = Math.min(Math.max(1, first.movie.pagecount), FILTER_SCAN_MAX_PAGES);
            if (!matches.isEmpty() && requestId == categoryRequestId) {
                postCategoryResult(buildFilteredResult(matches), requestId);
                posted = true;
            }

            int next = startPage + 1;
            while (next <= maxPage && requestId == categoryRequestId) {
                int end = Math.min(maxPage, next + FILTER_SCAN_BATCH - 1);
                final AbsXml[] pages = new AbsXml[end - next + 1];
                final okhttp3.HttpUrl[] urls = new okhttp3.HttpUrl[pages.length];
                for (int p = next; p <= end; p++) urls[p - next] = buildCmsListUrl(base, type, categoryId, p, cmsParams);
                final int pageType = type;
                final java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(pages.length);
                for (int i = 0; i < pages.length; i++) {
                    final int index = i;
                    final okhttp3.HttpUrl url = urls[i];
                    client.newCall(new okhttp3.Request.Builder().url(url).build()).enqueue(new okhttp3.Callback() {
                        @Override
                        public void onFailure(okhttp3.Call call, java.io.IOException e) {
                            latch.countDown();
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
                                latch.countDown();
                            }
                        }
                    });
                }
                try {
                    latch.await(25, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    break;
                }
                int before = matches.size();
                for (AbsXml pageData : pages) {
                    if (pageData != null && pageData.movie != null) {
                        collectFiltered(pageData.movie.videoList, clientOnly, seen, matches);
                    }
                }
                if (matches.size() > before && requestId == categoryRequestId) {
                    postCategoryResult(buildFilteredResult(matches), requestId);
                    posted = true;
                }
                next = end + 1;
            }
            if (requestId == categoryRequestId && !posted) {
                postCategoryResult(buildFilteredResult(matches), requestId);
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
        ArrayList<Movie.Video> matches = new ArrayList<>();
        HashSet<String> seen = new HashSet<>();
        AbsXml first = parseJson(null, sp.categoryContent(categoryId, String.valueOf(startPage), true, spiderFilters), sourceKey, 0);
        if (first == null || first.movie == null || first.movie.videoList == null) {
            postCategoryResult(null, requestId);
            return;
        }
        HashMap<String, String> clientOnly = clientOnlyDims(filters, first.movie.videoList, !first.movie.videoList.isEmpty());
        if (clientOnly.isEmpty()) {
            // spider 已经按条件给出结果，直接按原生分页返回
            postCategoryResult(first, requestId);
            return;
        }
        int maxPage = Math.min(Math.max(1, first.movie.pagecount), FILTER_SCAN_MAX_PAGES);
        collectFiltered(first.movie.videoList, clientOnly, seen, matches);
        boolean posted = false;
        if (!matches.isEmpty() && requestId == categoryRequestId) {
            postCategoryResult(buildFilteredResult(matches), requestId);
            posted = true;
        }
        for (int p = startPage + 1; p <= maxPage; p++) {
            if (requestId != categoryRequestId) return;
            AbsXml next = parseJson(null, sp.categoryContent(categoryId, String.valueOf(p), true, spiderFilters), sourceKey, 0);
            if (next == null || next.movie == null || next.movie.videoList == null || next.movie.videoList.isEmpty()) {
                break;
            }
            int before = matches.size();
            collectFiltered(next.movie.videoList, clientOnly, seen, matches);
            if (matches.size() > before && requestId == categoryRequestId) {
                postCategoryResult(buildFilteredResult(matches), requestId);
                posted = true;
            }
        }
        if (requestId == categoryRequestId && !posted) {
            postCategoryResult(buildFilteredResult(matches), requestId);
        }
    }

