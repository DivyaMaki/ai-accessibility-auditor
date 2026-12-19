
import "./SampleWebsite.css";

const products = [
  {
    id: 1,
    name: "Studio Wireless Headphones",
    category: "Audio",
    price: "$129",
    image:
      "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=700",
    alt: "Black wireless headphones",
    tag: "BESTSELLER",
  },
  {
    id: 2,
    name: "Minimal Smart Watch",
    category: "Wearables",
    price: "$189",
    image:
      "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=700",
    alt: "Minimal wristwatch with a dark strap",
    tag: "POPULAR",
  },
  {
    id: 3,
    name: "Everyday Camera",
    category: "Photography",
    price: "$249",
    image:
      "https://images.unsplash.com/photo-1516035069371-29a1b244cc32?w=700",
    alt: "Digital camera on a neutral background",
    tag: "NEW",
  },
  {
    id: 4,
    name: "Essential Travel Pack",
    category: "Accessories",
    price: "$79",
    image:
      "https://images.unsplash.com/photo-1553062407-98eeb64c6a62?w=700",
    alt: "Travel backpack",
    tag: "TRENDING",
  },
];

function Header() {
  return (
    <>
      <div className="announcement">
        Free shipping on orders above $100
      </div>

      <header className="store-header">
        <a className="brand" href="/sample">
          access<span>mart.</span>
        </a>

        <nav className="store-nav" aria-label="Main navigation">
          <a href="/sample">Home</a>
          <a href="/sample#products">Shop</a>
          <a href="/sample/about">About</a>
          <a href="/sample/contact">Contact</a>
        </nav>

        <a className="header-action" href="/sample/contact">
          Get in touch <span>↗</span>
        </a>
      </header>
    </>
  );
}

function Footer() {
  return (
    <footer className="store-footer">
      <div>
        <a className="brand footer-brand" href="/sample">
          access<span>mart.</span>
        </a>
        <p>Thoughtful products. Better everyday living.</p>
      </div>

      <div className="footer-links">
        <a href="/sample">Home</a>
        <a href="/sample/about">About</a>
        <a href="/sample/contact">Contact</a>
      </div>

      <p className="copyright">
        © 2026 AccessMart. Demo storefront.
      </p>
    </footer>
  );
}

function HomePage() {
  return (
    <>
      <section className="hero">
        <div className="hero-content">
          <span className="eyebrow">THE EVERYDAY COLLECTION</span>

          <h1>
            Make room for
            <br />
            <span>better living.</span>
          </h1>

          <p>
            Discover thoughtfully selected essentials
            that bring style, simplicity and function
            into your everyday life.
          </p>

          <a href="#products" className="primary-button">
            Explore collection <span>→</span>
          </a>

          <div className="hero-note">
            Curated essentials · Made for everyday
          </div>
        </div>

        <div className="hero-image">
          {/* INTENTIONAL ACCESSIBILITY ISSUE:
              This image has no alt attribute. */}
          <img
            src="https://images.unsplash.com/photo-1490312278390-ab64016e0aa9?w=1200"
            className="hero-photo"
          />
          <div className="image-caption">
            <span>01 / OUR COLLECTION</span>
            <span>Explore the everyday</span>
          </div>
        </div>
      </section>

      <section className="benefits">
        <div>
          <span>✦</span>
          <p>Thoughtfully selected</p>
        </div>
        <div>
          <span>↗</span>
          <p>Designed for everyday</p>
        </div>
        <div>
          <span>♡</span>
          <p>Quality you can trust</p>
        </div>
      </section>

      <section className="products-section" id="products">
        <div className="section-heading">
          <div>
            <span className="eyebrow">FIND YOUR FAVOURITES</span>
            <h2>Made for your everyday.</h2>
          </div>

          <p>
            A collection of useful things
            worth making space for.
          </p>
        </div>

        <div className="product-grid">
          {products.map((product) => (
            <article className="product-card" key={product.id}>
              <div className="product-image">
                <span className="product-tag">{product.tag}</span>
                <img src={product.image} alt={product.alt} />
              </div>

              <div className="product-details">
                <div>
                  <span className="product-category">
                    {product.category}
                  </span>
                  <h3>{product.name}</h3>
                </div>

                <strong>{product.price}</strong>
              </div>

              <button className="product-button" type="button">
                View product <span>↗</span>
              </button>
            </article>
          ))}
        </div>
      </section>

      <section className="promo-section">
        <div>
          <span className="eyebrow">A LITTLE SOMETHING FOR YOU</span>
          <h2>Good things shouldn't wait.</h2>
          <p>
            Find your next everyday favourite
            in our curated collection.
          </p>
        </div>

        {/* INTENTIONAL ACCESSIBILITY ISSUE:
            Poor text contrast for our auditor to detect. */}
        <span className="promo-badge">
          SPECIAL OFFER · LIMITED TIME
        </span>

        <a href="/sample/contact" className="light-button">
          Discover more →
        </a>
      </section>
    </>
  );
}

function AboutPage() {
  return (
    <section className="inner-page">
      <span className="eyebrow">OUR STORY</span>
      <h1>Good design. Everyday purpose.</h1>
      <p>
        AccessMart is a fictional lifestyle store created
        to explore thoughtful product experiences and
        modern e-commerce design.
      </p>

      <div className="about-highlight">
        <h2>Our philosophy</h2>
        <p>
          We believe everyday products should be
          useful, beautiful and accessible to everyone.
        </p>
      </div>
    </section>
  );
}

function ContactPage() {
  return (
    <section className="inner-page contact-page">
      <span className="eyebrow">WE'D LOVE TO HEAR FROM YOU</span>
      <h1>Let's start a conversation.</h1>
      <p>
        Have a question? Send our team a message.
      </p>

      <form className="contact-form">
        <div className="form-row">
          <input type="text" placeholder="Your name" />
          <input type="email" placeholder="Email address" />
        </div>

        <textarea placeholder="Tell us what's on your mind..." />

        <button type="submit" className="primary-button">
          Send message →
        </button>
      </form>
    </section>
  );
}

function SampleWebsite() {
  const path = window.location.pathname;

  return (
    <div className="store">
      <Header />

      {path === "/sample/about" ? (
        <AboutPage />
      ) : path === "/sample/contact" ? (
        <ContactPage />
      ) : (
        <HomePage />
      )}

      <Footer />
    </div>
  );
}

export default SampleWebsite;
