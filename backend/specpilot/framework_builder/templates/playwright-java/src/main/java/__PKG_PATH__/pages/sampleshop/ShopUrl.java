package __PKG__.pages.sampleshop;

import __PKG__.config.Config;
import java.net.URI;

/**
 * Sample only. The sample tests run against a public practice shop, not your BASE_URL,
 * so they work as soon as the framework is created.
 * The address comes from SAMPLE_APP_URL in environments/<env>.env.
 */
public final class ShopUrl {

    private ShopUrl() {
    }

    public static String of(String pagePath) {
        String base = Config.get().text("SAMPLE_APP_URL", "https://automation-practice-lab.onrender.com/e2e-shop/");
        return URI.create(base.endsWith("/") ? base : base + "/").resolve(pagePath).toString();
    }
}
