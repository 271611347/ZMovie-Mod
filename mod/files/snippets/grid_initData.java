    private void initData() {
        retryWhenResumed = false;
        silentRefreshingPageOne = false;
        if (mPage == 1) autoFilterPages = 0;
        if (!mSortData.available) {
            pageRequestInFlight = false;
            showEmpty();
            showCategoryStatus("分类信息暂未就绪，可重新加载分类", true);
            mCategoryRetry.setText("重新加载分类");
            return;
        }
        if (mPage == 1 && !ClientFilter.hasSelection(mSortData.filterSelect)) {
            CacheEntry cached = CATEGORY_PAGE_CACHE.get(buildPageCacheKey());
            long age = cached == null ? Long.MAX_VALUE : (System.currentTimeMillis() - cached.savedAtMs);
            if (cached != null && !cached.items.isEmpty() && age < CACHE_TTL_MS) {
                showSuccess();
                showCategoryStatus("", false);
                mGridAdapter.setNewData(new ArrayList<>(applyClientFilter(cached.items)));
                mPage = 2;
                maxPage = Math.max(1, cached.maxPage);
                if (mPage > maxPage) {
                    mGridAdapter.loadMoreEnd();
                } else {
                    mGridAdapter.loadMoreComplete();
                }
                if (age > SILENT_REFRESH_AGE_MS) {
                    silentRefreshingPageOne = true;
                    pageRequestInFlight = true;
                    activePageRequestId = sourceViewModel.getMovieList(mSortData, 1);
                }
                return;
            }
        }
        pageRequestInFlight = true;
        showLoading();
        categoryHandler.removeCallbacks(firstPageTimeout);
        boolean filterScan = ClientFilter.hasSelection(mSortData.filterSelect);
        showCategoryStatus(filterScan ? "正在筛选全部分类内容，请稍候…" : "正在加载分类内容…", false);
        categoryHandler.postDelayed(firstPageTimeout, filterScan ? 300000L : 10000L);
        if (mPage == 1) mGridAdapter.setNewData(new ArrayList<>());
        L.w("gridFeed start sort=" + (mSortData == null ? "null" : mSortData.name)
                + " id=" + (mSortData == null ? "" : mSortData.id)
                + " src=" + (ApiConfig.getInstance().getHomeBean() == null ? ""
                : ApiConfig.getInstance().getHomeBean().getKey()));
        activePageRequestId = sourceViewModel.getMovieList(mSortData, mPage);
    }

