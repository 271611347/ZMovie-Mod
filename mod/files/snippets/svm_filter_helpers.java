    private AbsXml fetchCmsPage(okhttp3.OkHttpClient client, okhttp3.HttpUrl base,
                                int type, String categoryId, int page, String sourceKey) {
        try {
            okhttp3.HttpUrl url = base.newBuilder()
                    .addQueryParameter("ac", type == 0 ? "videolist" : "detail")
                    .addQueryParameter("t", categoryId)
                    .addQueryParameter("pg", String.valueOf(page))
                    .addQueryParameter("pagesize", "100")
                    .build();
            okhttp3.Request request = new okhttp3.Request.Builder().url(url).build();
            try (okhttp3.Response response = client.newCall(request).execute()) {
                okhttp3.ResponseBody body = response.body();
                if (body == null) return null;
                String text = body.string();
                return type == 0
                        ? parseXml(null, text, sourceKey, 0)
                        : parseJson(null, text, sourceKey, 0);
            }
        } catch (Throwable th) {
            return null;
        }
    }

    private void loadCmsFilteredAll(String api, int type, String categoryId,
                                    String sourceKey, HashMap<String, String> filters, int requestId) {
        okhttp3.HttpUrl base = okhttp3.HttpUrl.parse(api);
        if (base == null) {
            postCategoryResult(null, requestId);
            return;
        }
        okhttp3.Dispatcher dispatcher = new okhttp3.Dispatcher();
        dispatcher.setMaxRequests(24);
        dispatcher.setMaxRequestsPerHost(10);
        okhttp3.OkHttpClient client = OkGo.getInstance().getOkHttpClient()
                .newBuilder().dispatcher(dispatcher).build();
        try {
            AbsXml first = fetchCmsPage(client, base, type, categoryId, 1, sourceKey);
            if (first == null || first.movie == null) {
                postCategoryResult(null, requestId);
                return;
            }
            ArrayList<Movie.Video> matches = new ArrayList<>();
            HashSet<String> seen = new HashSet<>();
            int maxPage = Math.max(1, first.movie.pagecount);
            collectFiltered(first.movie.videoList, filters, seen, matches);
            boolean posted = false;
            if (!matches.isEmpty() && requestId == categoryRequestId) {
                postCategoryResult(buildFilteredResult(matches), requestId);
                posted = true;
            }
            int page = 2;
            while (page <= maxPage && requestId == categoryRequestId) {
                int end = Math.min(maxPage, page + 9);
                final AbsXml[] pages = new AbsXml[end - page + 1];
                final java.util.concurrent.CountDownLatch latch =
                        new java.util.concurrent.CountDownLatch(pages.length);
                for (int p = page; p <= end; p++) {
                    final int index = p - page;
                    final int requestType = type;
                    okhttp3.HttpUrl url = base.newBuilder()
                            .addQueryParameter("ac", type == 0 ? "videolist" : "detail")
                            .addQueryParameter("t", categoryId)
                            .addQueryParameter("pg", String.valueOf(p))
                            .addQueryParameter("pagesize", "100")
                            .build();
                    final okhttp3.Request request = new okhttp3.Request.Builder().url(url).build();
                    client.newCall(request).enqueue(new okhttp3.Callback() {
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
                                    pages[index] = requestType == 0
                                            ? parseXml(null, text, sourceKey, 0)
                                            : parseJson(null, text, sourceKey, 0);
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
                    latch.await(45, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    break;
                }
                int before = matches.size();
                for (AbsXml pageData : pages) {
                    if (pageData != null && pageData.movie != null) {
                        collectFiltered(pageData.movie.videoList, filters, seen, matches);
                    }
                }
                if (matches.size() > before && requestId == categoryRequestId) {
                    postCategoryResult(buildFilteredResult(matches), requestId);
                    posted = true;
                }
                page = end + 1;
            }
            if (requestId == categoryRequestId && !posted) {
                postCategoryResult(buildFilteredResult(matches), requestId);
            }
        } finally {
            client.dispatcher().executorService().shutdown();
        }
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

    private static void collectFiltered(List<Movie.Video> source, HashMap<String, String> filters,
                                        HashSet<String> seen, ArrayList<Movie.Video> out) {
        if (source == null) return;
        List<Movie.Video> filtered = ClientFilter.apply(source, filters);
        for (Movie.Video video : filtered) {
            if (video == null) continue;
            String key = (video.id == null ? "" : video.id) + "|" + (video.name == null ? "" : video.name);
            if (seen.add(key)) out.add(video);
        }
    }

    private void loadSpiderFilteredAll(Spider sp, String categoryId, String sourceKey,
                                       HashMap<String, String> filters, int requestId) {
        ArrayList<Movie.Video> matches = new ArrayList<>();
        HashSet<String> seen = new HashSet<>();
        AbsXml first = parseJson(null, sp.categoryContent(categoryId, "1", true, filters), sourceKey, 0);
        if (first == null || first.movie == null) {
            postCategoryResult(null, requestId);
            return;
        }
        int maxPage = Math.max(1, first.movie.pagecount);
        collectFiltered(first.movie.videoList, filters, seen, matches);
        boolean posted = false;
        if (!matches.isEmpty() && requestId == categoryRequestId) {
            postCategoryResult(buildFilteredResult(matches), requestId);
            posted = true;
        }
        for (int page = 2; page <= maxPage; page++) {
            if (requestId != categoryRequestId) return;
            AbsXml next = parseJson(null, sp.categoryContent(categoryId, String.valueOf(page), true, filters), sourceKey, 0);
            if (next == null || next.movie == null || next.movie.videoList == null
                    || next.movie.videoList.isEmpty()) {
                break;
            }
            int before = matches.size();
            collectFiltered(next.movie.videoList, filters, seen, matches);
            if (matches.size() > before && requestId == categoryRequestId) {
                postCategoryResult(buildFilteredResult(matches), requestId);
                posted = true;
            }
        }
        if (requestId == categoryRequestId && !posted) {
            postCategoryResult(buildFilteredResult(matches), requestId);
        }
    }

