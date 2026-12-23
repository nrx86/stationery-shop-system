
const productList = document.getElementById("product-list");
const productCount = document.getElementById("product-count");

const addProductBtn = document.getElementById("add-product-btn");
const productFormSection = document.getElementById("product-form-section");
const productForm = document.getElementById("product-form");

const formTitle = document.getElementById("form-title");
const productIdInput = document.getElementById("product-id");
const productNameInput = document.getElementById("product-name");
const productPriceInput = document.getElementById("product-price");
const productQuantityInput = document.getElementById("product-quantity");

const cancelFormBtn = document.getElementById("cancel-form-btn");
const formMessage = document.getElementById("form-message");
const saveProductBtn = document.getElementById("save-product-btn");

let editingProductId = null;


// Display form messages

function showFormMessage(message, type) {
    formMessage.textContent = message;
    formMessage.className = `form-message ${type}`;
}


// Load and display products

async function loadProducts() {
    try {
        const response = await fetch("/api/products");

        if (!response.ok) {
            throw new Error("Unable to fetch products.");
        }

        const products = await response.json();

        if (!Array.isArray(products)) {
            throw new Error("Invalid product data received.");
        }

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

            // Create action buttons

            const actionsCell = document.createElement("td");
            actionsCell.classList.add("actions-cell");

            const editBtn = document.createElement("button");
            editBtn.type = "button";
            editBtn.textContent = "Edit";
            editBtn.classList.add("edit-btn");

            editBtn.addEventListener("click", () => {
                openEditForm(product);
            });

            const deleteBtn = document.createElement("button");
            deleteBtn.type = "button";
            deleteBtn.textContent = "Delete";
            deleteBtn.classList.add("delete-btn");

            deleteBtn.addEventListener("click", () => {
                deleteProduct(product);
            });

            actionsCell.append(editBtn, deleteBtn);

            row.append(
                idCell,
                nameCell,
                priceCell,
                quantityCell,
                statusCell,
                actionsCell
            );

            productList.appendChild(row);
        });

        return true;

    } catch (error) {
        productCount.textContent = "Unable to load products";

        productList.innerHTML = "";

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 6;
        cell.textContent = "Could not load inventory. Please try again.";

        row.appendChild(cell);
        productList.appendChild(row);

        console.error("Product loading error:", error);

        return false;
    }
}


// Open form for adding a product

function openAddForm() {
    editingProductId = null;

    productForm.reset();

    productIdInput.readOnly = false;

    formTitle.textContent = "Add New Product";

    formMessage.textContent = "";
    formMessage.className = "form-message";

    productFormSection.hidden = false;

    productFormSection.scrollIntoView({
        behavior: "smooth",
        block: "start"
    });
}


// Open form for editing a product

function openEditForm(product) {
    editingProductId = product.id;

    productIdInput.value = product.id;
    productNameInput.value = product.name;
    productPriceInput.value = product.price;
    productQuantityInput.value = product.quantity;

    productIdInput.readOnly = true;

    formTitle.textContent = "Edit Product";

    formMessage.textContent = "";
    formMessage.className = "form-message";

    productFormSection.hidden = false;

    productFormSection.scrollIntoView({
        behavior: "smooth",
        block: "start"
    });
}


// Close and reset the product form

function closeProductForm() {
    productForm.reset();

    editingProductId = null;

    productIdInput.readOnly = false;

    formMessage.textContent = "";
    formMessage.className = "form-message";

    productFormSection.hidden = true;
}


// Add or update a product

productForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    if (!productForm.reportValidity()) {
        return;
    }

    const product = {
        id: productIdInput.value.trim(),
        name: productNameInput.value.trim(),
        price: Number(productPriceInput.value),
        quantity: Number(productQuantityInput.value)
    };

    const isEditing = editingProductId !== null;

    const url = isEditing
        ? `/api/products/${encodeURIComponent(editingProductId)}`
        : "/api/products";

    const method = isEditing ? "PUT" : "POST";

    saveProductBtn.disabled = true;
    saveProductBtn.textContent = "Saving...";

    try {
        const response = await fetch(url, {
            method: method,
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(product)
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Unable to save product.");
        }

        const refreshed = await loadProducts();

        if (refreshed) {
            closeProductForm();
        } else {
            showFormMessage(
                "Product saved successfully, but the inventory could not refresh. Please reload the page.",
                "success"
            );
        }

    } catch (error) {
        showFormMessage(error.message, "error");
        console.error("Product save error:", error);

    } finally {
        saveProductBtn.disabled = false;
        saveProductBtn.textContent = "Save Product";
    }
});


// Delete a product

async function deleteProduct(product) {
    const confirmed = confirm(
        `Are you sure you want to delete "${product.name}"?`
    );

    if (!confirmed) {
        return;
    }

    try {
        const response = await fetch(
            `/api/products/${encodeURIComponent(product.id)}`,
            {
                method: "DELETE"
            }
        );

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Unable to delete product.");
        }

        const refreshed = await loadProducts();

        if (!refreshed) {
            alert(
                "Product deleted successfully, but the inventory could not refresh. Please reload the page."
            );
        }

    } catch (error) {
        alert(error.message);
        console.error("Product deletion error:", error);
    }
}


// Button event listeners

addProductBtn.addEventListener("click", openAddForm);

cancelFormBtn.addEventListener("click", closeProductForm);


// Initial inventory loading

loadProducts();
