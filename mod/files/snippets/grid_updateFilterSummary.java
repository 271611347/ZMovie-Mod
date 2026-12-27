    private void updateFilterSummary() {
        if (mCategorySummary == null || mSortData == null) return;
        if (mSortData.filters == null) mSortData.filters = new ArrayList<>();
        ClientFilter.ensure(mSortData.filters);
        StringBuilder summary = new StringBuilder(mSortData.name == null ? "分类" : mSortData.name);
        for (MovieSort.SortFilter filter : mSortData.filters) {
            String selected = mSortData.filterSelect.get(filter.key);
            if (selected == null || selected.isEmpty() || filter.values == null) continue;
            for (java.util.Map.Entry<String, String> entry : filter.values.entrySet()) {
                if (selected.equals(entry.getValue())) {
                    summary.append(" · ").append(filter.name).append("：").append(entry.getKey());
                    break;
                }
            }
        }
        mCategorySummary.setText(summary);
        mCategoryFilter.setVisibility(mSortData.filters.isEmpty() ? View.GONE : View.VISIBLE);
        mCategoryReset.setVisibility(mSortData.filterSelect.isEmpty() ? View.GONE : View.VISIBLE);
    }

