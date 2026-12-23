
const productList = document.getElementById("product-list");
const productCount = document.getElementById("product-count");

async function loadProducts() {
    try {
        const response = await fetch("/api/products");

        if (!response.ok) {
            throw new Error("Unable to fetch products.");
        }

        const products = await response.json();

        productList.innerHTML = "";

        productCount.textContent = `${products.length} products`;

        products.forEach((product) => {
            const row = document.createElement("tr");

            const idCell = document.createElement("td");
            idCell.textContent = product.id;

            const nameCell = document.createElement("td");
            nameCell.textContent = product.name;

            const priceCell = document.createElement("td");
            priceCell.textContent = new Intl.NumberFormat("en-IN", {
                style: "currency",
                currency: "INR"
            }).format(product.price);

            const quantityCell = document.createElement("td");
            quantityCell.textContent = product.quantity;

            const statusCell = document.createElement("td");
            statusCell.textContent =
                product.quantity > 0 ? "In Stock" : "Out of Stock";

            row.append(
                idCell,
                nameCell,
                priceCell,
                quantityCell,
                statusCell
            );

            productList.appendChild(row);
        });

    } catch (error) {
        productCount.textContent = "Unable to load products";

        productList.innerHTML = "";

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 5;
        cell.textContent = "Could not load inventory. Please try again.";

        row.appendChild(cell);
        productList.appendChild(row);

        console.error("Product loading error:", error);
    }
}

loadProducts();
