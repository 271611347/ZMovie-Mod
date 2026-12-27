    public GridFragment setArguments(MovieSort.SortData sortData) {
        this.mSortData = sortData;
        if (sortData != null) {
            if (sortData.filters == null) sortData.filters = new ArrayList<>();
            ClientFilter.ensure(sortData.filters);
        }
        return this;
    }

