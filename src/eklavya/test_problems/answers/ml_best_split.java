import java.util.*;

class Solution {
    public double[] solution(double[] x, int[] y) {
        int n = x.length;
        Integer[] order = new Integer[n];
        int[] left = new int[10];
        int[] right = new int[10];
        for (int i = 0; i < n; i++) {
            order[i] = i;
            right[y[i]]++;
        }
        Arrays.sort(order, (a, b) -> Double.compare(x[a], x[b]));

        double[] best = new double[0];
        for (int size = 1; size < n; size++) {
            int i = order[size - 1];
            left[y[i]]++;
            right[y[i]]--;
            if (x[order[size]] == x[i]) {
                continue;
            }
            double value = (weightedGini(left, size) + weightedGini(right, n - size)) / n;
            if (best.length == 0 || value < best[1] - 1e-9) {
                best = new double[] {x[i], value};
            }
        }
        return best;
    }

    // size of the side times its Gini impurity
    private double weightedGini(int[] counts, int size) {
        long squares = 0;
        for (int c : counts) {
            squares += (long) c * c;
        }
        return size - (double) squares / size;
    }
}
