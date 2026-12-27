    private List<Movie.Video> applyClientFilter(List<Movie.Video> source) {
        return ClientFilter.apply(source, mSortData == null ? null : mSortData.filterSelect);
    }

