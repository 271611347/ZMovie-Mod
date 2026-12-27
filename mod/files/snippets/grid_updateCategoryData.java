    public void updateCategoryData(MovieSort.SortData data) {
        if (mFilterDialog != null && mFilterDialog.isShowing()) mFilterDialog.dismiss();
        if (mSortData != null && mSortData.filterSelect != null) {
            for (MovieSort.SortFilter filter : data.filters) {
                String selected = mSortData.filterSelect.get(filter.key);
                if (selected != null && filter.values != null && filter.values.containsValue(selected)) {
                    data.filterSelect.put(filter.key, selected);
                }
            }
        }
        mSortData = data;
        if (mSortData.filters == null) mSortData.filters = new ArrayList<>();
        ClientFilter.ensure(mSortData.filters);
        mFilterDialog = null;
        updateFilterSummary();
    }

