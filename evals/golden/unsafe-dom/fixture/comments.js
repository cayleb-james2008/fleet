function appendComment(list, comment) {
  list.innerHTML += "<li>" + comment + "</li>";
}

module.exports = { appendComment };
