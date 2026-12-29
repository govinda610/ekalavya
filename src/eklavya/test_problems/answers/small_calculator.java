import java.util.*;

class Solution {
    private String text;
    private int at = 0;

    public long solution(String text) {
        this.text = text;
        return sum();
    }

    private long sum() {
        long total = product();
        while (at < text.length() && (text.charAt(at) == '+' || text.charAt(at) == '-')) {
            char sign = text.charAt(at++);
            long next = product();
            total += sign == '+' ? next : -next;
        }
        return total;
    }

    private long product() {
        long result = value();
        while (at < text.length() && text.charAt(at) == '*') {
            at++;
            result *= value();
        }
        return result;
    }

    private long value() {
        if (text.charAt(at) == '(') {
            at++;
            long inside = sum();
            at++;   // the closing bracket
            return inside;
        }
        long number = 0;
        while (at < text.length() && Character.isDigit(text.charAt(at))) {
            number = number * 10 + text.charAt(at++) - '0';
        }
        return number;
    }
}
