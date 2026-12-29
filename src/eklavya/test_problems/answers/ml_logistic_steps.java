import java.util.*;

class Solution {
    public double[] solution(double[][] rows, int[] y, double rate, int steps) {
        int n = rows.length, features = rows[0].length;
        double[] weights = new double[features + 1];   // the last one is the bias
        for (int step = 0; step < steps; step++) {
            double[] gradient = new double[features + 1];
            for (int i = 0; i < n; i++) {
                double z = weights[features];
                for (int j = 0; j < features; j++) {
                    z += weights[j] * rows[i][j];
                }
                double error = 1 / (1 + Math.exp(-z)) - y[i];
                for (int j = 0; j < features; j++) {
                    gradient[j] += error * rows[i][j];
                }
                gradient[features] += error;
            }
            for (int j = 0; j <= features; j++) {
                weights[j] -= rate * gradient[j] / n;
            }
        }
        return weights;
    }
}
