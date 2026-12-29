import java.util.*;

class Solution {
    public double[][] solution(double[][] points, double[][] centres, int rounds) {
        int k = centres.length, dims = points[0].length;
        for (int round = 0; round < rounds; round++) {
            double[][] sums = new double[k][dims];
            int[] sizes = new int[k];
            for (double[] point : points) {
                int c = nearest(point, centres);
                sizes[c]++;
                for (int d = 0; d < dims; d++) {
                    sums[c][d] += point[d];
                }
            }
            boolean changed = false;
            double[][] moved = new double[k][];
            for (int c = 0; c < k; c++) {
                if (sizes[c] == 0) {
                    moved[c] = centres[c];
                    continue;
                }
                for (int d = 0; d < dims; d++) {
                    sums[c][d] /= sizes[c];
                }
                moved[c] = sums[c];
                changed |= !Arrays.equals(moved[c], centres[c]);
            }
            if (!changed) {
                break;
            }
            centres = moved;
        }
        return centres;
    }

    private int nearest(double[] point, double[][] centres) {
        int best = 0;
        double bestDistance = Double.MAX_VALUE;
        for (int c = 0; c < centres.length; c++) {
            double distance = 0;
            for (int d = 0; d < point.length; d++) {
                double gap = point[d] - centres[c][d];
                distance += gap * gap;
            }
            if (distance < bestDistance) {
                best = c;
                bestDistance = distance;
            }
        }
        return best;
    }
}
