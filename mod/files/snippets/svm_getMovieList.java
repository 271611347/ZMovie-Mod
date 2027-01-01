    public int getMovieList(MovieSort.SortData sortData, int page) {
        final int requestId = ++categoryRequestId;
        OkGo.getInstance().cancelTag(categoryRequestTag);
        if (OfficialCategoryFeed.isOfficialCategory(sortData)) {
            final String categoryId = sortData.id;
            final HashMap<String, String> selectedFilters = new HashMap<>(sortData.filterSelect);
            mExecutorService.execute(() -> {
                if (requestId != categoryRequestId) return;
                try {
                    AbsXml data = OfficialCategoryFeed.fetchPage(categoryId, page, selectedFilters);
                    postCategoryResult(data, requestId);
                } catch (Throwable th) {
                    L.e(th);
                    postCategoryResult(null, requestId);
                }
            });
            return requestId;
        }
        SiteBean homeSourceBean = sortData == null || TextUtils.isEmpty(sortData.sourceKey)
                ? ApiConfig.getInstance().getHomeBean() : ApiConfig.getInstance().getSiteBean(sortData.sourceKey);
        if (homeSourceBean == null || sortData == null || !sortData.available) {
            postCategoryResult(null, requestId);
            return requestId;
        }

        final String categoryId = sortData.id;
        final HashMap<String, String> selectedFilters = new HashMap<>(sortData.filterSelect);
        final int startPage = Math.max(1, page);
        int type = homeSourceBean.getType();
        if (type == 3) {
            mExecutorService.execute(() -> {
                if (requestId != categoryRequestId) return;
                try {
                    Spider sp = ApiConfig.getInstance().getCSP(homeSourceBean);
                    if (sp == null || requestId != categoryRequestId) {
                        postCategoryResult(null, requestId);
                        return;
                    }
                    if (ClientFilter.hasSelection(selectedFilters)) {
                        loadSpiderFilteredAll(sp, categoryId, homeSourceBean.getKey(), selectedFilters, requestId, startPage);
                        return;
                    }
                    AbsXml data = parseJson(null,
                            sp.categoryContent(categoryId, String.valueOf(startPage), true, selectedFilters),
                            homeSourceBean.getKey(), 0);
                    postCategoryResult(data, requestId);
                } catch (Throwable th) {
                    L.e(th);
                    postCategoryResult(null, requestId);
                }
            });
        } else if (type == 0 || type == 1) {
            if (ClientFilter.hasSelection(selectedFilters)) {
                final String batchApi = sanitizeHttpUrl(homeSourceBean.getApi());
                if (!batchApi.isEmpty()) {
                    mExecutorService.execute(() -> {
                        if (requestId != categoryRequestId) return;
                        try {
                            loadCmsFilteredAll(batchApi, type, categoryId, homeSourceBean.getKey(), selectedFilters, requestId, startPage, sortData.name);
                        } catch (Throwable th) {
                            L.e(th);
                            postCategoryResult(null, requestId);
                        }
                    });
                    return requestId;
                }
            }
            OkGo.<AbsXml>get(homeSourceBean.getApi())
                    .tag(categoryRequestTag)
                    .params("ac", type == 0 ? "videolist" : "detail")
                    .params("t", categoryId)
                    .params("pg", page)
                    .execute(new AbsCallback<AbsXml>() {

                        @Override
                        public AbsXml convertResponse(okhttp3.Response response) throws Throwable {
                            okhttp3.ResponseBody responseBody = response.body();
                            if (responseBody == null) {
                                throw new IllegalStateException("网络请求错误");
                            }
                            if (requestId != categoryRequestId) {
                                responseBody.close();
                                return null;
                            }
                            String body = responseBody.string();
                            if (requestId != categoryRequestId) return null;
                            return type == 0
                                    ? parseXml(null, body, homeSourceBean.getKey(), 0)
                                    : parseJson(null, body, homeSourceBean.getKey(), 0);
                        }

                        @Override
                        public void onSuccess(Response<AbsXml> response) {
                            postCategoryResult(response.body(), requestId);
                        }

                        @Override
                        public void onError(Response<AbsXml> response) {
                            super.onError(response);
                            postCategoryResult(null, requestId);
                        }
                    });
        } else {
            postCategoryResult(null, requestId);
        }
        return requestId;
    }

