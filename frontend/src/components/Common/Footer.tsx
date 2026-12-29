export function Footer() {
  return (
    <footer className="border-t px-6 py-4">
      <p className="text-center text-sm text-muted-foreground">
        COD Budget Engine · {new Date().getFullYear()}
      </p>
    </footer>
  )
}
