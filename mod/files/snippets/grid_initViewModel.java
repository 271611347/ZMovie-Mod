    private void initViewModel() {
        sourceViewModel = new ViewModelProvider(this).get(SourceViewModel.class);
        sourceViewModel.listResult.observe(getViewLifecycleOwner(), new Observer<AbsXml>() {
            @Override
            public void onChanged(AbsXml absXml) {
                if (sourceViewModel.getLastPostedCategoryRequestId() != activePageRequestId) return;
                categoryHandler.removeCallbacks(firstPageTimeout);
                pageRequestInFlight = false;
                boolean wasSilentRefresh = silentRefreshingPageOne;
                silentRefreshingPageOne = false;
                int count = (absXml == null || absXml.movie == null || absXml.movie.videoList == null)
                        ? -1 : absXml.movie.videoList.size();
                L.w("gridFeed page=" + mPage + " count=" + count + " maxPage=" + maxPage);
                boolean filtering = ClientFilter.hasSelection(mSortData.filterSelect);
                // 选中筛选时 VM 已经按有效条件过滤过（服务端认的参数 + 分类映射 + 本地窗口），
                // 网格不再用元数据二次过滤，避免把服务端/分类口径下应有的条目漏掉
                List<Movie.Video> displayList;
                if (absXml == null || absXml.movie == null || absXml.movie.videoList == null) {
                    displayList = new ArrayList<>();
                } else if (filtering) {
                    displayList = absXml.movie.videoList;
                } else {
                    displayList = applyClientFilter(absXml.movie.videoList);
                }
                if (absXml == null || absXml.movie == null || absXml.movie.videoList == null) {
                    if (wasSilentRefresh) return;
                    if (mPage == 1) {
                        if (trySwitchToBackupSource()) return;
                        showEmpty();
                        showCategoryStatus("加载失败，请检查网络或重试", true);
                    } else mGridAdapter.loadMoreFail();
                    return;
                }
                if (absXml.movie.videoList.size() > 0) {
                    if (wasSilentRefresh) {
                        CATEGORY_PAGE_CACHE.put(buildPageCacheKey(),
                                new CacheEntry(absXml.movie.videoList, absXml.movie.pagecount, System.currentTimeMillis()));
                        if (mPage == 2 && mGridAdapter != null && mGridView != null
                                && mGridView.computeVerticalScrollOffset() <= 16) {
                            mGridAdapter.setNewData(displayList);
                        }
                        maxPage = absXml.movie.pagecount;
                        return;
                    }
                    if (mPage == 1) {
                        boolean restoreFocus = mCategoryRetry.hasFocus();
                        showSuccess();
                        mGridAdapter.setNewData(displayList);
                        CATEGORY_PAGE_CACHE.put(buildPageCacheKey(),
                                new CacheEntry(absXml.movie.videoList, absXml.movie.pagecount, System.currentTimeMillis()));
                        showCategoryStatus("", false);
                        if (restoreFocus) mGridView.post(() -> focusRememberedItem());
                    } else {
                        if (!filtering) {
                            mGridAdapter.addData(displayList);
                        } else {
                            HashSet<String> existingKeys = new HashSet<>();
                            HashSet<String> existingNamePics = new HashSet<>();
                            for (Movie.Video existing : mGridAdapter.getData()) {
                                if (existing == null) continue;
                                existingKeys.add((existing.id == null ? "" : existing.id)
                                        + "|" + (existing.name == null ? "" : existing.name));
                                existingNamePics.add((existing.name == null ? "" : existing.name)
                                        + "|" + (existing.pic == null ? "" : existing.pic));
                            }
                            ArrayList<Movie.Video> extra = new ArrayList<>();
                            for (Movie.Video video : displayList) {
                                if (video == null) continue;
                                String key = (video.id == null ? "" : video.id)
                                        + "|" + (video.name == null ? "" : video.name);
                                String np = (video.name == null ? "" : video.name)
                                        + "|" + (video.pic == null ? "" : video.pic);
                                if (existingKeys.add(key) && existingNamePics.add(np)) extra.add(video);
                            }
                            if (!extra.isEmpty()) {
                                mGridAdapter.addData(extra);
                                showCategoryStatus("", false);
                            }
                        }
                    }
                    mPage++;
                    maxPage = absXml.movie.pagecount;
                } else {
                    if (wasSilentRefresh) return;
                    if (filtering) {
                        // 这一窗口没有命中，但后面窗口可能还有；推进页码继续找，直到扫完源站全部分页
                        mPage++;
                        maxPage = Math.max(1, absXml.movie.pagecount);
                        showCategoryStatus("正在筛选全部分类内容，请稍候…", false);
                    } else if (mPage == 1) {
                        showEmpty();
                        showCategoryStatus(mSortData.filters.isEmpty() ? "暂无内容，可稍后重新加载"
                                : "暂无匹配内容，可调整或重置筛选", true);
                        mCategoryRetry.setText("重新加载");
                    }
                }
                if (mPage > maxPage || (absXml.movie.videoList.isEmpty() && !filtering)) {
                    mGridAdapter.loadMoreEnd();
                    if (mGridAdapter.getData().isEmpty()) {
                        showEmpty();
                        showCategoryStatus("暂无匹配内容，可调整或重置筛选", true);
                        mCategoryRetry.setText("重新加载");
                    }
                } else {
                    mGridAdapter.loadMoreComplete();
                }
                if (filtering && mGridAdapter != null && mGridAdapter.getData().isEmpty()
                        && mPage <= maxPage && autoFilterPages < 20000) {
                    autoFilterPages++;
                    triggerNextPageLoad();
                }
            }
        });
    }

