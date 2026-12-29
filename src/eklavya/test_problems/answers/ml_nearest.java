import java.util.*;

class Solution {
    public int[] solution(double[][] points, int[] labels, double[][] queries, int k) {
        int[] answers = new int[queries.length];
        for (int q = 0; q < queries.length; q++) {
            double[] distance = new double[points.length];
            Integer[] order = new Integer[points.length];
            for (int i = 0; i < points.length; i++) {
                order[i] = i;
                for (int d = 0; d < points[i].length; d++) {
                    double gap = points[i][d] - queries[q][d];
                    distance[i] += gap * gap;
                }
            }
            // the sort is stable, so of equal distances the earlier point stays first
            Arrays.sort(order, (a, b) -> Double.compare(distance[a], distance[b]));

            Map<Integer, Integer> votes = new TreeMap<>();
            for (int i = 0; i < k; i++) {
                votes.merge(labels[order[i]], 1, Integer::sum);
            }
            int most = 0;
            for (Map.Entry<Integer, Integer> vote : votes.entrySet()) {
                if (vote.getValue() > most) {
                    most = vote.getValue();
                    answers[q] = vote.getKey();
                }
            }
        }
        return answers;
    }
}
