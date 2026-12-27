package org.jarvis.personal;

public class AddressTest {
    public static void main(String[] args) {
        if (!"https://asistan.example.com/m".equals(Address.parse(" ASISTAN.example.com "))) {
            throw new AssertionError("Adres");
        }
        for (String u : new String[]{"http://example.com", "example.org/route", "example.org?next=a",
               "file:///test", "host.local", "127.0.0.1", "example.org:443", "n@example.org",
               "xn--test.example.org", "example.org#x", "name.company\\extra"}) {
            if (Address.parse(u)!=null) throw new AssertionError("Kabul edilmemeli");
        }
        System.out.println("Address OK");
    }
}