import java.util.*;

class Solution {
    public String[] solution(String[] posts, int k) {
        Map<String, Integer> counts = new HashMap<>();
        for (String post : posts) {
            for (String tag : new HashSet<>(Arrays.asList(post.toLowerCase().split(",")))) {
                counts.merge(tag, 1, Integer::sum);
            }
        }
        List<String> tags = new ArrayList<>(counts.keySet());
        tags.sort((a, b) -> {
            int byCount = Integer.compare(counts.get(b), counts.get(a));
            return byCount != 0 ? byCount : a.compareTo(b);
        });
        return tags.subList(0, Math.min(k, tags.size())).toArray(new String[0]);
    }
}
